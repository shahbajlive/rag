#!/bin/bash
# Custom entrypoint for OpenSearch to fix ARM64/M4 JVM crashes
# This script sets JVM options to disable SVE before starting OpenSearch

# Set JVM options to disable SVE (Scalable Vector Extension) for ARM64/M4 compatibility
export OPENSEARCH_JAVA_OPTS="${OPENSEARCH_JAVA_OPTS} -XX:UseSVE=0"

# Call the original OpenSearch entrypoint
exec /usr/share/opensearch/bin/opensearch-docker-entrypoint.sh "$@"

