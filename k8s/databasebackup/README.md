# DatabaseBackup: PostgreSQL backups with a custom resource and controller

Lab 5 extends the ItemSpace deployment from lab 4 with a `DatabaseBackup` custom
resource (`backup.example.com/v1alpha1`) and a controller that turns every
`DatabaseBackup` into a `CronJob` running `pg_dump`.

## Who creates what

| Object | Created by |
|---|---|
| `CronJob users-db-backup` | our **databasebackup-controller** (from the `DatabaseBackup` spec, with `ownerReferences` to it) |
| `Job` | built-in **CronJob controller** of kube-controller-manager, on schedule (or manually with `kubectl create job --from=cronjob/...`) |
| `Pod` | built-in **Job controller** of kube-controller-manager, from the Job pod template |

The `pg_dump -Fc` container writes the archive to a temp file in the PVC mounted at
`/backups`, renames it to `<db>-<UTC timestamp>-<pod>.dump` on success and prints the
path in the logs. On failure it removes the temp file and exits with an error code.

## Files

```text
controller/
├── controller.py              # list + watch + reconcile loop (Python kubernetes client)
├── test_controller.py         # unit tests for the CronJob builder and work queue
├── requirements.txt
└── Dockerfile
k8s/databasebackup/
├── namespace.yaml             # namespace demo
├── databasebackup-crd.yaml    # CustomResourceDefinition
├── databasebackup.yaml        # DatabaseBackup users-db-backup
├── databasebackup-invalid.yaml# copy without spec.schedule (validation check)
├── connection-secret.yaml     # Secret users-db-connection (demo values)
├── backup-pvc.yaml            # PVC postgres-backups (default StorageClass)
├── rbac.yaml                  # ServiceAccount, Role, RoleBinding
├── controller-deployment.yaml # controller Deployment
└── restore-helper.yaml        # Pod with psql + backup PVC for restore checks
```

## Controller logic

1. On start it LISTs `databasebackups` in `demo`, queues every object and WATCHes from the
   list `resourceVersion`. The watch is reopened after each 30 s session; on `410 Gone`
   the controller LISTs again.
2. Reconcile reads the `DatabaseBackup`, then the `CronJob` with the same name:
   * missing → create it with `ownerReferences` (UID of the `DatabaseBackup`);
   * schedule / timeZone / concurrencyPolicy / spec hash differ → `patch`;
   * the CronJob exists but is not owned by this `DatabaseBackup` → log a `CONFLICT`
     and leave it untouched.
3. Managed CronJobs (label `app.kubernetes.io/managed-by=databasebackup-controller`)
   are watched too, so a deleted CronJob is recreated right away. A full resync runs
   every 60 s as a safety net. The work queue keeps one entry per key and a single
   worker processes it, so repeated events never create duplicates.

## Secret preparation

`connection-secret.yaml` contains demo values for the PostgreSQL from the lab 4 chart
(release `itemspace` in namespace `demo`):

| Key | Value |
|---|---|
| `PGHOST` | `itemspace-postgres.demo.svc.cluster.local` |
| `PGPORT` | `5432` |
| `PGDATABASE` | `itemspace` |
| `PGUSER` | `postgres` |
| `PGPASSWORD` | `postgres` |

The same Secret can be created without a file:

```powershell
kubectl create secret generic users-db-connection -n demo `
  --from-literal=PGHOST=itemspace-postgres.demo.svc.cluster.local `
  --from-literal=PGPORT=5432 --from-literal=PGDATABASE=itemspace `
  --from-literal=PGUSER=postgres --from-literal=PGPASSWORD=postgres
```

## Installation

Requirements: Kubernetes 1.27+ (`CronJob.spec.timeZone`), kubectl, Helm 3, Docker, kind.

```powershell
# 1. cluster and PostgreSQL from lab 4
kind create cluster --name lab5
kubectl apply -f k8s/databasebackup/namespace.yaml
helm upgrade --install itemspace k8s/itemspace -n demo --set ingress.enabled=false

# control record for the restore check
$pg = kubectl get pod -n demo -l app=postgres -o name
kubectl exec -n demo $pg -- psql -U postgres -d itemspace -c "INSERT INTO items (name, description, price) VALUES ('BACKUP-CONTROL-RECORD', 'Control record for restore check (lab 5)', 555.55);"

# 2. CRD, Secret, PVC, custom resource
kubectl apply -f k8s/databasebackup/databasebackup-crd.yaml
kubectl wait --for=condition=Established crd/databasebackups.backup.example.com
kubectl apply -f k8s/databasebackup/connection-secret.yaml
kubectl apply -f k8s/databasebackup/backup-pvc.yaml
kubectl apply -f k8s/databasebackup/databasebackup.yaml
kubectl get databasebackups.backup.example.com -n demo

# validation check (expects: spec.schedule: Required value)
kubectl create --dry-run=server -f k8s/databasebackup/databasebackup-invalid.yaml

# 3. controller image, RBAC and Deployment
docker build -t yelenaker/databasebackup-controller:latest controller
kind load docker-image yelenaker/databasebackup-controller:latest --name lab5
kubectl apply -f k8s/databasebackup/rbac.yaml
kubectl apply -f k8s/databasebackup/controller-deployment.yaml
kubectl rollout status deployment/databasebackup-controller -n demo
```

## Demo checks

```powershell
# 1. CronJob is created; change the schedule and check the same CronJob is updated
kubectl get databasebackup,cronjob -n demo
kubectl edit databasebackup users-db-backup -n demo
kubectl get cronjob users-db-backup -n demo -o custom-columns=NAME:.metadata.name,UID:.metadata.uid,SCHEDULE:.spec.schedule

# 2. delete the managed CronJob, the controller recreates it
kubectl delete cronjob users-db-backup -n demo
kubectl get cronjob -n demo
kubectl logs deploy/databasebackup-controller -n demo

# 3. manual backup and restore into an empty test DB
kubectl create job backup-manual --from=cronjob/users-db-backup -n demo
kubectl wait --for=condition=complete job/backup-manual -n demo --timeout=120s
kubectl logs job/backup-manual -n demo
kubectl apply -f k8s/databasebackup/restore-helper.yaml
kubectl exec -n demo backup-inspector -- ls -l /backups
kubectl exec -n demo backup-inspector -- pg_restore --list /backups/<file>.dump
kubectl exec -n demo backup-inspector -- createdb restore_test
kubectl exec -n demo backup-inspector -- pg_restore --no-owner -d restore_test /backups/<file>.dump
kubectl exec -n demo backup-inspector -- psql -d restore_test -c "SELECT * FROM items WHERE name = 'BACKUP-CONTROL-RECORD';"

# 4. RBAC
$sa = "system:serviceaccount:demo:databasebackup-controller"
kubectl auth can-i list databasebackups.backup.example.com -n demo --as=$sa   # yes
kubectl auth can-i create cronjobs.batch -n demo --as=$sa                      # yes
kubectl auth can-i list secrets -n demo --as=$sa                               # no
```

## Unit tests

```powershell
pip install -r controller/requirements.txt pytest
python -m pytest controller
```

## Cleanup

```powershell
kubectl delete namespace demo
kubectl delete crd databasebackups.backup.example.com
kind delete cluster --name lab5
```
