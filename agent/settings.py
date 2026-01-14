#
#  Copyright 2025 The InfiniFlow Authors. All Rights Reserved.
#
#  Licensed under the Apache License, Version 2.0 (the "License");
#  you may not use this file except in compliance with the License.
#  You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
#

FLOAT_ZERO = 1e-8
PARAM_MAXDEPTH = 5

# Multi-Agent Cooperation Configuration
MAX_SUBAGENT_DEPTH = 3          # Maximum nesting depth for subagents
MAX_SUBAGENTS_PER_AGENT = 10    # Maximum subagents a single agent can spawn
MAX_TOTAL_SUBAGENTS = 50        # Maximum total subagents in a workflow
DEFAULT_SUBAGENT_TIMEOUT = 300  # Default timeout in seconds
MAX_SUBAGENT_TIMEOUT = 1800     # Maximum allowed timeout
DEFAULT_MAX_RETRIES = 3         # Default retry attempts
MAX_TOTAL_TOKENS = 1000000      # Maximum tokens across all subagents
