// A push to main delivers prod (ATI's oan-cluster, release participant-reg in namespace participant-registry), as the
// Farmer registry's main pipeline does: it builds the images from main's tree as <version>-main.<BUILD_NUMBER>, pushes
// them to ECR, packages the chart with them, deploys that chart to prod after a server dry run, and publishes the same
// archive to oan-helm repository/main/. main is updated only by merging staging, so the tree is one develop and
// staging already ran; the approved pull request is the approval.
// The operator actions prod-dry-run, prod-deploy and prod-rollback (ci/pipelines/operator.groovy) stay for the pinned
// chart. The first install is not here: the release must exist (oan-helm environments/ati/install/participant-registry.sh).
def call() {
    pipeline {
        // The agent that builds the develop images (ci/pipelines/dev.groovy). Only 'Deploy prod' runs elsewhere.
        agent { label 'oan-ci-deploy' }

        options {
            disableConcurrentBuilds()
            // Agents are on-demand machines: if one is lost mid-build, run the build again.
            retry(count: 2, conditions: [agent(), nonresumable()])
            timestamps()
            timeout(time: 120, unit: 'MINUTES')
        }

        environment {
            AWS_ACCOUNT_ID = "379220350808"
            AWS_REGION     = "ap-south-1"
            ECR_REGISTRY   = "${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
            // Kubeconfig (Jenkins "Secret file") for ATI's oan-cluster; ci/deploy/oan-chart-prod.json names the same one.
            KUBECONFIG_CREDENTIAL = "prod-participant-kubeconfig"
            // Stage 'Publish chart': a maintainer's token for now; the GitHub App replaces this credential when it is configured.
            OAN_HELM_FORK_CRED_ID = "oan-helm-fork-token"
        }

        stages {
            stage('Checkout') {
                steps {
                    checkout scm
                    script {
                        if (env.BRANCH_NAME != 'main' || env.CHANGE_ID) { error('Prod delivery requires the main branch') }
                        env.SOURCE_COMMIT = sh(returnStdout: true, script: 'git rev-parse --verify HEAD').trim()
                        if (!(env.SOURCE_COMMIT ==~ /[0-9a-f]{40}/)) { error('Invalid source commit') }
                        // <version>-main.<build>: the tag of every image and the version of the chart (ci/image_names.py).
                        env.IMAGE_TAG = sh(returnStdout: true,
                            script: 'python3 ci/image_names.py tag main "$BUILD_NUMBER"').trim()
                        // The platform the images are built on: appVersion of the chart, as in every Dockerfile.
                        env.RP_VERSION = sh(returnStdout: true, script: 'python3 ci/image_names.py platform').trim()
                        currentBuild.description = 'Prod ' + env.IMAGE_TAG
                    }
                }
            }

            stage('Validate chart pin') {
                // The pinned-chart consumer, as on every develop build: no network, no cluster.
                steps {
                    sh 'docker run --rm --network none --entrypoint python -v "$PWD:/work:ro" -w /work openg2p/openg2p-registry-staff-api:${RP_VERSION} -m unittest discover -s test -p test_oan_chart.py -v'
                }
            }

            stage('Check deploy script') {
                // ci/validate.sh, the checks GitHub runs too, in the pinned Python image, before any image is built.
                steps {
                    sh 'docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -v "$PWD:/work:ro" -w /work python:3.11.14-slim sh -c "pip install -q --root-user-action=ignore --disable-pip-version-check pytest==8.4.2 ruff==0.17.2 PyYAML==6.0.2 Jinja2==3.1.6 && bash ci/validate.sh"'
                }
            }

            stage('Checks green') {
                // Nothing reaches prod unless every GitHub check of this commit passed (ci/deploy/require-green-checks.sh).
                steps {
                    withCredentials([usernamePassword(credentialsId: "${OAN_HELM_FORK_CRED_ID}", usernameVariable: 'GH_USER', passwordVariable: 'GH_TOKEN')]) {
                        sh 'bash ci/deploy/require-green-checks.sh Centre-for-Open-Societal-Systems/participant-registry "$SOURCE_COMMIT"'
                    }
                }
            }

            stage('ECR Login') {
                environment { DOCKER_CONFIG = "${env.WORKSPACE}/.docker-${env.BUILD_TAG}" }
                steps {
                    withCredentials([[$class: 'AmazonWebServicesCredentialsBinding', credentialsId: 'aws-ecr-creds']]) {
                        // Keep the buildx/compose CLI plugins visible from the per-build config dir.
                        sh 'mkdir -p "$DOCKER_CONFIG"; chmod 700 "$DOCKER_CONFIG"; if [ -d "$HOME/.docker/cli-plugins" ]; then ln -sfn "$HOME/.docker/cli-plugins" "$DOCKER_CONFIG/cli-plugins"; fi'
                        sh "aws ecr get-login-password --region ${AWS_REGION} | docker login --username AWS --password-stdin ${ECR_REGISTRY}"
                    }
                }
            }

            stage('Build & Push') {
                // The six images of the develop pipeline, from main's tree (ci/build/images.sh). The digests go to
                // .build/image-digests.tsv for the stage 'Package chart'.
                environment { DOCKER_CONFIG = "${env.WORKSPACE}/.docker-${env.BUILD_TAG}" }
                steps {
                    withCredentials([[$class: 'AmazonWebServicesCredentialsBinding', credentialsId: 'aws-ecr-creds']]) {
                        sh 'bash ci/build/images.sh "$IMAGE_TAG"'
                    }
                }
            }

            stage('Package chart') {
                // helm/openg2p-participant-registry with this build's images. The deploy installs this archive and
                // 'Publish chart' publishes the same one, so what runs on prod is what oan-helm lists.
                options { timeout(time: 15, unit: 'MINUTES') }
                steps {
                    sh 'bash ci/deploy/package-chart.sh'
                    stash name: 'built-chart', includes: 'built-chart/**'
                }
            }

            stage('Deploy prod') {
                // ATI allows only the Jenkins controller's address, so this stage runs on the built-in node's label
                // (one executor, "only jobs with this label"), shared with the operator job. The dry run goes first in
                // the same shell: if it, the cluster check, the hosts check or the older-chart check fails, nothing is
                // applied. --atomic in deploy-prod.sh restores the previous revision when the upgrade fails; database
                // changes made by the startup migrations and the db-seed hook stay (docs/prod-rollback.md).
                agent { label 'ati-prod-deploy' }
                options { timeout(time: 45, unit: 'MINUTES') }
                steps {
                    checkout scm
                    sh 'rm -rf built-chart'
                    unstash 'built-chart'
                    withCredentials([file(credentialsId: 'prod-participant-kubeconfig', variable: 'KUBECONFIG')]) {
                        sh '''
                            set -eu
                            BUILT_CHART_DIR="$PWD/built-chart" DRY_RUN=1 bash ci/deploy/deploy-prod.sh
                            BUILT_CHART_DIR="$PWD/built-chart" DRY_RUN=0 bash ci/deploy/deploy-prod.sh
                        '''
                    }
                    script { currentBuild.description = 'Prod runs ' + env.IMAGE_TAG }
                }
            }

            stage('Publish chart') {
                // The last stage. After the deploy (a failed deploy fails the build, so this never runs for it): add
                // the archive of 'Package chart' to oan-helm repository/main/. If publishing fails the stage is
                // UNSTABLE; prod already runs the build.
                options { timeout(time: 15, unit: 'MINUTES') }
                steps {
                    catchError(buildResult: 'UNSTABLE', stageResult: 'UNSTABLE') {
                        withCredentials([usernamePassword(credentialsId: "${OAN_HELM_FORK_CRED_ID}", usernameVariable: 'GH_USER', passwordVariable: 'GH_TOKEN')]) {
                            sh 'bash ci/deploy/publish-chart.sh'
                        }
                    }
                }
            }
        }

        post {
            failure {
                script {
                    // Mail the DevOps list and the commit author, as Farmer's pipelines do; a controller without SMTP
                    // must not hide the failure.
                    try {
                        def author = ''
                        try { author = sh(script: "git log -1 --pretty=format:'%ae'", returnStdout: true).trim() } catch (ignored) { author = '' }
                        def recipients = ['simretyibeltal@gmail.com', 'pavanns.ns@gmail.com']
                        if (author && !author.contains('noreply')) { recipients = [author] + recipients }
                        mail(
                            to: recipients.unique().join(', '),
                            subject: "Build FAILED: ${env.JOB_NAME} #${env.BUILD_NUMBER}",
                            body: "Participant Registry prod build or deploy failed.\n\nJob:     ${env.JOB_NAME}\nBranch:  ${env.BRANCH_NAME}\nBuild:   #${env.BUILD_NUMBER}\nURL:     ${env.BUILD_URL}\nConsole: ${env.BUILD_URL}console\n\nJenkins"
                        )
                    } catch (err) {
                        echo "notification not sent: ${err.message}"
                    }
                }
            }
            always {
                sh 'docker image prune -f || true'
                sh 'rm -rf "${WORKSPACE}/.docker-${BUILD_TAG}"'
            }
        }
    }
}
return this
