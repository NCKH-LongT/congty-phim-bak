pipeline {
  agent { label 'netverse-docker' }
  options {
    timestamps()
    disableConcurrentBuilds()
    skipDefaultCheckout(true)
    buildDiscarder(logRotator(numToKeepStr: '20'))
    timeout(time: 45, unit: 'MINUTES')
  }
  triggers { githubPush() }
  environment {
    // Persistent release/data location on the deployment agent, outside its workspace.
    DEPLOY_PATH = '/srv/netverse-jenkins-agent/deployments/ai-neo'
    // Production routing overrides legacy local values in the secret env file.
    NEO_DEPLOY_PORT = '18081'
    NEO_DEPLOY_PUBLIC_URL = 'https://congty.tiemnet.fun'
  }
  stages {
    stage('Checkout main') {
      steps {
        checkout scm
        sh '''#!/usr/bin/env bash
set -euo pipefail
# checkout scm already fetched origin/main with the configured Jenkins credential.
# Only inspect local refs here; shell Git commands do not inherit that credential.
test "$(git rev-parse HEAD)" = "$(git rev-parse refs/remotes/origin/main)" || {
  echo 'Checkout must match origin/main. Set the Jenkins SCM Branch Specifier to */main.' >&2
  exit 1
}
'''
      }
    }
    stage('Docker prerequisites') {
      steps { sh 'docker info >/dev/null && docker compose version' }
    }
    stage('Test') {
      steps {
        sh 'docker build --target test -t "ai-neo:test-${BUILD_NUMBER}" .'
        // Fast deployment gate; the complete suite remains available in the test image.
        sh '''docker run --rm --network none -e PYTHONPATH=/app/tests:/app "ai-neo:test-${BUILD_NUMBER}" \
          python -m unittest -q \
          test_deploy_local test_deploy_port test_deploy_storage \
          test_n8n_bindings test_http_accounts test_http_turnstile \
          test_model_connection test_transport test_studio_input_limits \
          test_http_studio test_resource_limits \
          test_iso_foundation test_http_iso \
          test_company_builder test_direct_film_foundation test_legacy_film_retirement \
          test_governance test_department_skills'''
      }
    }
    stage('Docker build') {
      steps {
        sh 'docker build --target production -t "ai-neo:ci-${BUILD_NUMBER}" .'
      }
    }
    stage('Prepare production config') {
      steps {
        withCredentials([file(credentialsId: 'ai-neo-prod-env', variable: 'NEO_PROD_ENV_FILE')]) {
          sh 'bash scripts/deploy-local.sh prepare'
        }
      }
    }
    stage('Build optional Whisper') {
      steps {
        withCredentials([file(credentialsId: 'ai-neo-prod-env', variable: 'NEO_PROD_ENV_FILE')]) {
          sh '''if grep -Eq '^COMPOSE_PROFILES=.*film-whisper' "$NEO_PROD_ENV_FILE"; then
            docker build -f Dockerfile.whisper -t "ai-neo:whisper-${BUILD_NUMBER}" .
          fi'''
        }
      }
    }
    stage('Validate production config') {
      steps { sh 'bash scripts/deploy-local.sh validate' }
    }
    stage('Check production port') {
      steps { sh 'bash scripts/deploy-local.sh check-port' }
    }
    stage('Prepare application storage') {
      steps { sh 'bash scripts/deploy-local.sh prepare-storage' }
    }
    stage('Start data services') {
      steps { sh 'bash scripts/deploy-local.sh start-data' }
    }
    stage('Migrate database') {
      steps { sh 'bash scripts/deploy-local.sh migrate' }
    }
    stage('Submit requested Liêm ISO draft') {
      when {
        expression {
          return sh(returnStatus: true, script: "git log -1 --format=%B | grep -Fxq 'ISO-Work-Order: liem-iso-film-6rooms-20261119'") == 0
        }
      }
      steps { sh 'bash scripts/deploy-local.sh request-iso-film-draft' }
    }
    stage('Enable Liêm Studio ISO publishing') {
      when {
        expression {
          return sh(returnStatus: true, script: "git log -1 --format=%B | grep -Fxq 'ISO-Work-Order: liem-studio-enable-reviewed-pilot'") == 0
        }
      }
      steps {
        sh 'bash scripts/deploy-local.sh enable-liem-iso-pilot > liem-iso-pilot-receipt.txt'
        archiveArtifacts artifacts: 'liem-iso-pilot-receipt.txt'
      }
    }
    stage('Restore Liêm Studio ISO API access') {
      when {
        expression {
          return sh(returnStatus: true, script: "git log -1 --format=%B | grep -Fxq 'ISO-Work-Order: liem-studio-restore-api-access'") == 0
        }
      }
      steps {
        sh 'bash scripts/deploy-local.sh restore-liem-iso-access > liem-iso-access-receipt.txt'
        archiveArtifacts artifacts: 'liem-iso-access-receipt.txt'
      }
    }
    stage('Start application') {
      steps { sh 'bash scripts/deploy-local.sh start-app' }
    }
    stage('API health') {
      steps { sh 'bash scripts/deploy-local.sh health-api' }
    }
    stage('Web health') {
      steps { sh 'bash scripts/deploy-local.sh health-web' }
    }
    stage('Service status') {
      steps { sh 'bash scripts/deploy-local.sh health-services' }
    }
    stage('Finalize release') {
      steps { sh 'bash scripts/deploy-local.sh finalize' }
    }
  }
  post {
    unsuccessful {
      script {
        if (fileExists("${env.DEPLOY_PATH}/releases/${env.BUILD_NUMBER}/.started")) {
          sh 'bash scripts/deploy-local.sh logs || true'
          archiveArtifacts artifacts: 'ci-logs/*.log', allowEmptyArchive: true
          sh 'bash scripts/deploy-local.sh rollback || true'
        }
      }
      echo 'CI/CD failed. See Jenkins console; container logs are archived if deployment started.'
    }
  }
}
