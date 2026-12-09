// Sample 3: Heavy credentials usage — exercises secret detection and rewriting

pipeline {
    agent any

    environment {
        // credentials() binding in environment block
        ARTIFACTORY_CREDS   = credentials('artifactory-user-pass')
        SONAR_TOKEN         = credentials('sonar-token')
        DEPLOY_API_KEY      = credentials('prod-deploy-api-key')
    }

    stages {
        stage('Checkout') {
            steps {
                git url: 'https://github.com/example/backend-service.git', branch: 'release/2.x'
            }
        }

        stage('Build') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'artifactory-user-pass',
                        usernameVariable: 'ART_USER',
                        passwordVariable: 'ART_PASS'
                    )
                ]) {
                    sh '''
                        mvn clean package \
                            -Dmaven.repo.remote=https://artifactory.example.com/repo \
                            -Dartifactory.user=$ART_USER \
                            -Dartifactory.pass=$ART_PASS
                    '''
                }
            }
        }

        stage('Code analysis') {
            steps {
                withCredentials([string(credentialsId: 'sonar-token', variable: 'SONAR_LOGIN')]) {
                    sh 'mvn sonar:sonar -Dsonar.login=$SONAR_LOGIN -Dsonar.host.url=https://sonar.example.com'
                }
            }
        }

        stage('Publish to Artifactory') {
            steps {
                withCredentials([
                    usernamePassword(
                        credentialsId: 'artifactory-user-pass',
                        usernameVariable: 'ART_USER',
                        passwordVariable: 'ART_PASS'
                    )
                ]) {
                    sh 'mvn deploy -DaltDeploymentRepository=releases::default::https://artifactory.example.com/releases'
                }
            }
        }

        stage('Deploy to production') {
            when { branch 'release/*' }
            steps {
                withCredentials([
                    sshUserPrivateKey(credentialsId: 'prod-deploy-ssh-key', keyFileVariable: 'SSH_KEY'),
                    string(credentialsId: 'prod-deploy-api-key', variable: 'API_KEY')
                ]) {
                    sh '''
                        ssh -i $SSH_KEY -o StrictHostKeyChecking=no deploy@prod.example.com \
                            "curl -sX POST https://deploy.example.com/api/deploy \
                             -H 'Authorization: Bearer $API_KEY' \
                             -d '{\"version\": \"$BUILD_NUMBER\"}'"
                    '''
                }
            }
        }

        stage('Notify on failure') {
            when { expression { currentBuild.result == 'FAILURE' } }
            steps {
                emailext(
                    subject: "FAILED: ${env.JOB_NAME} #${env.BUILD_NUMBER}",
                    body: "Build failed. See: ${env.BUILD_URL}",
                    to: 'oncall@example.com'
                )
            }
        }
    }

    post {
        success {
            slackSend channel: '#releases', color: 'good',
                message: "Released ${env.JOB_NAME} #${env.BUILD_NUMBER}"
        }
        failure {
            mail to: 'oncall@example.com',
                subject: "FAILED: ${env.JOB_NAME}",
                body: "See ${env.BUILD_URL}"
        }
    }
}
