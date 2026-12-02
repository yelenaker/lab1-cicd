from types import SimpleNamespace

from controller import HASH_ANNOTATION, WorkQueue, build_cronjob, needs_update

BACKUP = {
    "metadata": {"name": "users-db-backup", "namespace": "demo", "uid": "1234"},
    "spec": {
        "schedule": "0 2 * * *",
        "timeZone": "Etc/UTC",
        "connectionSecretName": "users-db-connection",
        "backupPVCName": "postgres-backups",
    },
}


def test_build_cronjob_maps_spec():
    cj = build_cronjob(BACKUP)
    pod = cj["spec"]["jobTemplate"]["spec"]["template"]["spec"]
    container = pod["containers"][0]

    assert cj["metadata"]["name"] == "users-db-backup"
    assert cj["metadata"]["ownerReferences"][0]["uid"] == "1234"
    assert cj["spec"]["schedule"] == "0 2 * * *"
    assert cj["spec"]["timeZone"] == "Etc/UTC"
    assert cj["spec"]["concurrencyPolicy"] == "Forbid"
    assert container["envFrom"][0]["secretRef"]["name"] == "users-db-connection"
    assert container["volumeMounts"][0]["mountPath"] == "/backups"
    assert pod["volumes"][0]["persistentVolumeClaim"]["claimName"] == "postgres-backups"
    assert "pg_dump -Fc" in container["command"][2]


def test_needs_update_detects_schedule_change():
    desired = build_cronjob(BACKUP)
    current = SimpleNamespace(
        metadata=SimpleNamespace(annotations=dict(desired["metadata"]["annotations"])),
        spec=SimpleNamespace(schedule="0 2 * * *", time_zone="Etc/UTC", concurrency_policy="Forbid"),
    )
    assert not needs_update(current, desired)

    current.spec.schedule = "*/5 * * * *"
    assert needs_update(current, desired)

    current.spec.schedule = "0 2 * * *"
    current.metadata.annotations[HASH_ANNOTATION] = "old"
    assert needs_update(current, desired)


def test_work_queue_deduplicates_keys():
    q = WorkQueue()
    for _ in range(3):
        q.add("demo/users-db-backup")
    q.add("demo/other")
    assert q.get() == "demo/users-db-backup"
    assert q.get() == "demo/other"
    assert q._queue.empty()
