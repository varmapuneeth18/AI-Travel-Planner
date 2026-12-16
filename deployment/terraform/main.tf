terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "us-central1"
}

variable "frontend_origin" {
  type = string
}

# Create the secret value yourself: `gcloud secrets versions add anthropic-api-key --data-file=-`
resource "google_secret_manager_secret" "anthropic" {
  secret_id = "anthropic-api-key"
  replication {
    auto {}
  }
}

resource "google_cloud_run_v2_service" "api" {
  name     = "travel-planner-api"
  location = var.region

  template {
    scaling {
      min_instance_count = 0
      max_instance_count = 5
    }

    containers {
      image = "gcr.io/${var.project_id}/travel-planner-api"
      env {
        name  = "CORS_ORIGINS"
        value = var.frontend_origin
      }
      env {
        name = "ANTHROPIC_API_KEY"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.anthropic.secret_id
            version = "latest"
          }
        }
      }
    }
  }
}
