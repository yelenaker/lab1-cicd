# ItemSpace Helm Chart

## Overview

ItemSpace is a web application consisting of:
- **Frontend:** React SPA served by Nginx.
- **Backend:** FastAPI REST API.
- **Database:** PostgreSQL.
- **Migrations:** Alembic database migration Job.
- **Ingress:** NGINX Ingress Controller for external HTTP access.

This Helm chart deploys all application components into a Kubernetes cluster.

## Chart structure

```text
k8s/itemspace/
├── Chart.yaml
├── values.yaml
├── README.md
└── templates/
    ├── _helpers.tpl
    ├── postgres.yaml
    ├── backend.yaml
    ├── frontend.yaml
    ├── migrations.yaml
    └── ingress.yaml
```

## Requirements

- Kubernetes cluster
- Helm 3 or newer
- NGINX Ingress Controller
- Access to the container images:
  - `yelenaker/lab1-cicd:latest`
  - `yelenaker/lab1-cicd-frontend:latest`
  - `yelenaker/lab1-cicd-migrations:latest`

## Configuration

Application parameters are configured in `values.yaml`.

Main configurable values:

| Parameter | Description |
|---|---|
| `postgres.image` | PostgreSQL container image |
| `postgres.database` | Database name |
| `postgres.username` | Database username |
| `postgres.password` | Database password |
| `postgres.storage` | Persistent volume size |
| `backend.image` | Backend container image |
| `backend.replicas` | Backend replica count |
| `frontend.image` | Frontend container image |
| `frontend.replicas` | Frontend replica count |
| `migrations.image` | Migration container image |
| `ingress.enabled` | Enable or disable Ingress |
| `ingress.host` | Application hostname |

## Installation

Validate the chart:

```bash
helm lint k8s/itemspace
```

Preview Kubernetes manifests:

```bash
helm template itemspace k8s/itemspace
```

Install the application:

```bash
helm upgrade --install itemspace k8s/itemspace
```

Check the release:

```bash
helm list
kubectl get pods
kubectl get services
kubectl get ingress
```

## Accessing the application

The default Ingress hostname is:

```text
itemspace.local
```

For local development, add the following entry to the hosts file:

```text
127.0.0.1 itemspace.local
```

If using port forwarding:

```bash
kubectl port-forward -n ingress-nginx service/ingress-nginx-controller 8081:80
```

Open:

```text
http://itemspace.local:8081
```

The API is available at:

```text
http://itemspace.local:8081/api/items
```

## Upgrading

After changing chart configuration or templates:

```bash
helm upgrade itemspace k8s/itemspace
```

## Packaging

Create a packaged Helm chart:

```bash
helm package k8s/itemspace
```

This produces:

```text
itemspace-0.1.0.tgz
```

## Uninstallation

Remove the Helm release:

```bash
helm uninstall itemspace
```

## Notes

PostgreSQL data is stored in a PersistentVolumeClaim. Database schema migrations are applied by a Kubernetes Job before the backend starts.

The application uses Kubernetes Services for internal communication and Ingress for external HTTP routing.