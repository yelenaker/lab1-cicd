"""DatabaseBackup controller.

Watches DatabaseBackup custom resources (backup.example.com/v1alpha1) and keeps
a CronJob with the same name in sync with each of them. The CronJob runs
pg_dump on schedule and stores the archive in the PVC from the resource spec.
"""

import hashlib
import json
import logging
import os
import queue
import threading
import time

from kubernetes import client, config, watch
from kubernetes.client.rest import ApiException
from kubernetes.config.config_exception import ConfigException

GROUP = "backup.example.com"
VERSION = "v1alpha1"
PLURAL = "databasebackups"
KIND = "DatabaseBackup"

NAMESPACE = os.getenv("WATCH_NAMESPACE", "demo")
BACKUP_IMAGE = os.getenv("BACKUP_IMAGE", "postgres:16-alpine")
RESYNC_SECONDS = int(os.getenv("RESYNC_SECONDS", "60"))
WATCH_TIMEOUT = 30

MANAGER = "databasebackup-controller"
MANAGED_LABEL = "app.kubernetes.io/managed-by"
HASH_ANNOTATION = "backup.example.com/spec-hash"

# pg_dump writes to a temp file first, so a failed run never leaves a broken .dump
BACKUP_SCRIPT = """set -u
ts=$(date -u +%Y%m%dT%H%M%SZ)
final="/backups/${PGDATABASE}-${ts}-${HOSTNAME}.dump"
tmp="${final}.tmp"
echo "Starting pg_dump of ${PGDATABASE} from ${PGHOST}:${PGPORT}"
if pg_dump -Fc -f "$tmp"; then
  mv "$tmp" "$final"
  echo "Backup completed: $final ($(du -h "$final" | cut -f1))"
else
  code=$?
  rm -f "$tmp"
  echo "Backup failed with exit code $code" >&2
  exit $code
fi
"""

log = logging.getLogger("databasebackup-controller")


class WorkQueue:
    """FIFO queue that keeps one entry per key, so a burst of events gives one reconcile."""

    def __init__(self):
        self._queue = queue.Queue()
        self._pending = set()
        self._lock = threading.Lock()

    def add(self, key):
        with self._lock:
            if key in self._pending:
                return
            self._pending.add(key)
        self._queue.put(key)

    def get(self):
        key = self._queue.get()
        with self._lock:
            self._pending.discard(key)
        return key


def build_cronjob(backup):
    """Return the desired CronJob (as a dict) for a DatabaseBackup object."""
    meta = backup["metadata"]
    spec = backup["spec"]
    labels = {MANAGED_LABEL: MANAGER, "backup.example.com/name": meta["name"]}

    cron_spec = {
        "schedule": spec["schedule"],
        "timeZone": spec.get("timeZone", "Etc/UTC"),
        "concurrencyPolicy": "Forbid",
        "successfulJobsHistoryLimit": 3,
        "failedJobsHistoryLimit": 3,
        "jobTemplate": {
            "metadata": {"labels": labels},
            "spec": {
                "backoffLimit": 1,
                "template": {
                    "metadata": {"labels": labels},
                    "spec": {
                        "restartPolicy": "Never",
                        "containers": [
                            {
                                "name": "pg-dump",
                                "image": BACKUP_IMAGE,
                                "command": ["/bin/sh", "-c", BACKUP_SCRIPT],
                                "envFrom": [{"secretRef": {"name": spec["connectionSecretName"]}}],
                                "volumeMounts": [{"name": "backups", "mountPath": "/backups"}],
                            }
                        ],
                        "volumes": [
                            {
                                "name": "backups",
                                "persistentVolumeClaim": {"claimName": spec["backupPVCName"]},
                            }
                        ],
                    },
                },
            },
        },
    }
    spec_hash = hashlib.sha256(json.dumps(cron_spec, sort_keys=True).encode()).hexdigest()[:16]

    return {
        "apiVersion": "batch/v1",
        "kind": "CronJob",
        "metadata": {
            "name": meta["name"],
            "namespace": meta["namespace"],
            "labels": labels,
            "annotations": {HASH_ANNOTATION: spec_hash},
            "ownerReferences": [
                {
                    "apiVersion": f"{GROUP}/{VERSION}",
                    "kind": KIND,
                    "name": meta["name"],
                    "uid": meta["uid"],
                    "controller": True,
                }
            ],
        },
        "spec": cron_spec,
    }


def needs_update(current, desired):
    """Compare the managed fields of an existing CronJob (V1CronJob) with the desired dict."""
    annotations = current.metadata.annotations or {}
    return (
        current.spec.schedule != desired["spec"]["schedule"]
        or current.spec.time_zone != desired["spec"]["timeZone"]
        or current.spec.concurrency_policy != desired["spec"]["concurrencyPolicy"]
        or annotations.get(HASH_ANNOTATION) != desired["metadata"]["annotations"][HASH_ANNOTATION]
    )


class Controller:
    def __init__(self):
        try:
            config.load_incluster_config()
        except ConfigException:
            config.load_kube_config()  # local run outside the cluster
        self.custom = client.CustomObjectsApi()
        self.batch = client.BatchV1Api()
        self.queue = WorkQueue()

    # ---------- reconcile ----------

    def reconcile(self, key):
        namespace, name = key.split("/", 1)
        try:
            backup = self.custom.get_namespaced_custom_object(GROUP, VERSION, namespace, PLURAL, name)
        except ApiException as e:
            if e.status == 404:
                log.info("%s: DatabaseBackup is gone, CronJob is removed by the garbage collector", key)
                return
            raise

        desired = build_cronjob(backup)
        uid = backup["metadata"]["uid"]

        try:
            current = self.batch.read_namespaced_cron_job(name, namespace)
        except ApiException as e:
            if e.status != 404:
                raise
            try:
                self.batch.create_namespaced_cron_job(namespace, desired)
                log.info("%s: CronJob created (schedule=%r, timeZone=%s)",
                         key, desired["spec"]["schedule"], desired["spec"]["timeZone"])
            except ApiException as ce:
                if ce.status != 409:
                    raise
                # someone created it between read and create, next event will reconcile again
                log.info("%s: CronJob already exists, skipping create", key)
            return

        owners = current.metadata.owner_references or []
        if not any(o.uid == uid for o in owners):
            log.warning("%s: CONFLICT - CronJob with this name exists and is not owned by "
                        "DatabaseBackup uid=%s, leaving it untouched", key, uid)
            return

        if needs_update(current, desired):
            self.batch.patch_namespaced_cron_job(name, namespace, desired)
            log.info("%s: CronJob updated (schedule %r -> %r, timeZone %s -> %s)", key,
                     current.spec.schedule, desired["spec"]["schedule"],
                     current.spec.time_zone, desired["spec"]["timeZone"])
        else:
            log.debug("%s: CronJob is in sync", key)

    def worker(self):
        while True:
            key = self.queue.get()
            try:
                self.reconcile(key)
            except Exception:
                log.exception("%s: reconcile failed, retrying in 5s", key)
                threading.Timer(5, self.queue.add, args=(key,)).start()

    # ---------- list + watch ----------

    def watch_loop(self, kind, list_fn, **kwargs):
        """LIST, enqueue every object, then WATCH from the list resourceVersion.

        The watch is reopened after each timeout; on 410 Gone we LIST again.
        """
        resource_version = None
        while True:
            try:
                if resource_version is None:
                    snapshot = list_fn(**kwargs)
                    items, resource_version = _items_and_rv(snapshot)
                    log.info("LIST %s: %d object(s), resourceVersion=%s", kind, len(items), resource_version)
                    for item in items:
                        self.queue.add(_key(item))

                stream = watch.Watch()
                for event in stream.stream(list_fn, resource_version=resource_version,
                                           timeout_seconds=WATCH_TIMEOUT, **kwargs):
                    obj = event["object"]
                    if event["type"] == "ERROR":
                        if isinstance(obj, dict) and obj.get("code") == 410:
                            raise ApiException(status=410, reason="Gone")
                        continue
                    resource_version = _meta(obj)["resourceVersion"]
                    if event["type"] in ("ADDED", "MODIFIED", "DELETED"):
                        log.info("WATCH %s %s %s", kind, event["type"], _key(obj))
                        self.queue.add(_key(obj))
            except ApiException as e:
                if e.status == 410:
                    log.info("WATCH %s: 410 Gone, resourceVersion is too old, re-listing", kind)
                    resource_version = None
                else:
                    log.error("WATCH %s failed: %s %s, retrying in 5s", kind, e.status, e.reason)
                    time.sleep(5)
            except Exception:
                log.exception("WATCH %s failed, retrying in 5s", kind)
                time.sleep(5)

    def resync_loop(self):
        """Periodic full reconcile as a safety net for missed events."""
        while True:
            time.sleep(RESYNC_SECONDS)
            try:
                snapshot = self.custom.list_namespaced_custom_object(GROUP, VERSION, NAMESPACE, PLURAL)
                for item in snapshot["items"]:
                    self.queue.add(_key(item))
                log.debug("resync: %d DatabaseBackup(s) queued", len(snapshot["items"]))
            except Exception:
                log.exception("resync failed")

    def run(self):
        log.info("Starting controller: namespace=%s, backup image=%s, resync=%ss",
                 NAMESPACE, BACKUP_IMAGE, RESYNC_SECONDS)
        threads = [
            threading.Thread(target=self.worker, name="worker"),
            threading.Thread(target=self.watch_loop, name="watch-backups", kwargs=dict(
                kind="databasebackups", list_fn=self.custom.list_namespaced_custom_object,
                group=GROUP, version=VERSION, namespace=NAMESPACE, plural=PLURAL)),
            threading.Thread(target=self.watch_loop, name="watch-cronjobs", kwargs=dict(
                kind="cronjobs", list_fn=self.batch.list_namespaced_cron_job,
                namespace=NAMESPACE, label_selector=f"{MANAGED_LABEL}={MANAGER}")),
            threading.Thread(target=self.resync_loop, name="resync"),
        ]
        for t in threads:
            t.daemon = True
            t.start()
        while all(t.is_alive() for t in threads):
            time.sleep(1)
        raise SystemExit("a controller thread stopped unexpectedly")


def _meta(obj):
    """metadata as a dict for both raw dicts (custom objects) and typed models (CronJob)."""
    if isinstance(obj, dict):
        return obj["metadata"]
    return {"name": obj.metadata.name, "namespace": obj.metadata.namespace,
            "resourceVersion": obj.metadata.resource_version}


def _key(obj):
    meta = _meta(obj)
    return f"{meta['namespace']}/{meta['name']}"


def _items_and_rv(snapshot):
    if isinstance(snapshot, dict):
        return snapshot["items"], snapshot["metadata"]["resourceVersion"]
    return snapshot.items, snapshot.metadata.resource_version


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)-7s [%(threadName)s] %(message)s")
    Controller().run()
