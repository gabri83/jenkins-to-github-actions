// Sample 2: Messy scripted Jenkinsfile with multiple plugins, docker, Sonar, Slack
// This exercises AI translation and plugin mapping.

node('docker-agent') {
    def IMAGE_NAME = 'myorg/myapp'
    def IMAGE_TAG  = "${env.BUILD_NUMBER}"

    stage('Checkout') {
        checkout scm
        sh 'git submodule update --init --recursive'
    }

    stage('Install dependencies') {
        nodejs(nodeJSInstallationName: 'NodeJS 18') {
            sh 'npm ci'
        }
    }

    stage('Lint & Test') {
        sh 'npm run lint'
        sh 'npm test -- --reporter=junit --reporter-options output=test-results.xml'
        junit 'test-results.xml'
    }

    stage('SonarQube analysis') {
        withSonarQubeEnv('SonarQube') {
            sh './gradlew sonarqube -Dsonar.projectKey=myapp'
        }
    }

    stage('Quality Gate') {
        timeout(time: 5, unit: 'MINUTES') {
            waitForQualityGate abortPipeline: true
        }
    }

    stage('Docker build & push') {
        docker.withRegistry('https://registry.hub.docker.com', 'dockerhub-creds') {
            def image = docker.build("${IMAGE_NAME}:${IMAGE_TAG}")
            image.push()
            image.push('latest')
        }
    }

    stage('Deploy to staging') {
        sshagent(credentials: ['deploy-key']) {
            sh """
                ssh -o StrictHostKeyChecking=no deploy@staging.example.com \\
                    'docker pull ${IMAGE_NAME}:${IMAGE_TAG} && \\
                     docker stop myapp || true && \\
                     docker run -d --name myapp -p 80:3000 ${IMAGE_NAME}:${IMAGE_TAG}'
            """
        }
    }

    stage('Notify') {
        slackSend(
            channel: '#builds',
            color: 'good',
            message: "✅ ${env.JOB_NAME} #${env.BUILD_NUMBER} deployed to staging — ${env.BUILD_URL}"
        )
    }
}
