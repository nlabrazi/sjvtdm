@Library('nabster-ci') _

pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
    }

    stages {
        stage('Notify start') {
            steps {
                notifyTelegram('started')
                sh 'rm -rf .security-reports'
            }
        }

        stage('Python CI') {
            agent {
                docker {
                    image 'python:3.15.2'
                    reuseNode true
                }
            }

            stages {
                stage('Install') {
                    steps {
                        sh 'python -m venv .venv'
                        sh '.venv/bin/python -m pip install -r requirements-dev.txt'
                    }
                }

                stage('Unit tests') {
                    steps {
                        sh '.venv/bin/python -m coverage run -m unittest discover -s tests -v'
                    }
                    post {
                        always {
                            sh '''
                                .venv/bin/python -m coverage report
                                .venv/bin/python -m coverage xml
                                .venv/bin/python -m coverage html
                            '''
                            archiveArtifacts artifacts: 'coverage.xml,htmlcov/**', allowEmptyArchive: true
                        }
                    }
                }
            }
        }

        stage('Security scan') {
            steps {
                securityScan(
                    semgrepConfigs: ['p/owasp-top-ten', 'p/python']
                )
            }
        }
    }

    post {
        success {
            notifyTelegram('success')
        }

        failure {
            notifyTelegram('failed')
        }
    }
}
