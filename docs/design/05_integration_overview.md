# Integration Overview

## Overview

This document provides a high-level overview of how all features integrate together: Working Memory, Telegram Bot, Multi-Agent Cooperation, and Enhanced Code Execution.

## Feature Integration Matrix

| Feature | Working Memory | Telegram Bot | Multi-Agent | Code Exec | RAG | Long-term Memory |
|---------|---------------|-------------|-------------|-----------|-----|------------------|
| **Working Memory** | - | ✅ Uses | ✅ Shares | ✅ Updates | ✅ Compatible | ✅ Archives to |
| **Telegram Bot** | ✅ Uses | - | ✅ Supports | ✅ Supports | ✅ Uses | ✅ Uses |
| **Multi-Agent** | ✅ Shares | ✅ Supports | - | ✅ Uses | ✅ Uses | ✅ Uses |
| **Code Exec** | ✅ Updates | ✅ Supports | ✅ Supports | - | ✅ Compatible | ✅ Compatible |
| **RAG** | ✅ Compatible | ✅ Uses | ✅ Uses | ✅ Compatible | - | ✅ Compatible |
| **Long-term Memory** | ✅ Receives | ✅ Uses | ✅ Uses | ✅ Compatible | ✅ Compatible | - |

## Context Assembly Priority

When an agent needs context, it retrieves from multiple sources in this priority order:

```
1. Working Memory (Project Context) - Highest Priority
   ↓
2. RAG (Knowledge Base) - Medium Priority
   ↓
3. Long-term Memory (Historical) - Lower Priority
```

### Rationale

- **Working Memory**: Most recent, project-specific, active state
- **RAG**: Authoritative documentation, ground truth
- **Long-term Memory**: Historical patterns, learned behaviors

## Complete System Architecture

```mermaid
graph TB
    subgraph "User Interfaces"
        Telegram[Telegram Bot]
        WebUI[Web UI]
    end
    
    subgraph "RAGFlow API Layer"
        API[RAGFlow API]
        TelegramAPI[Telegram App]
    end
    
    subgraph "Agent System"
        MainAgent[Main Agent]
        Orchestrator[Agent Orchestrator]
        SubAgent1[Sub Agent 1]
        SubAgent2[Sub Agent 2]
    end
    
    subgraph "Context Sources"
        RAG[RAG Engine]
        WorkingMem[Working Memory]
        LongTermMem[Long-term Memory]
    end
    
    subgraph "Tools"
        CodeExec[Code Executor]
        OtherTools[Other Tools]
    end
    
    Telegram --> TelegramAPI
    WebUI --> API
    TelegramAPI --> API
    API --> MainAgent
    
    MainAgent --> Orchestrator
    Orchestrator --> SubAgent1
    Orchestrator --> SubAgent2
    
    MainAgent --> RAG
    MainAgent --> WorkingMem
    MainAgent --> LongTermMem
    
    SubAgent1 --> WorkingMem
    SubAgent2 --> WorkingMem
    
    MainAgent --> CodeExec
    SubAgent1 --> CodeExec
    
    CodeExec --> WorkingMem
    WorkingMem --> LongTermMem
```

## Integration Points

### 1. Working Memory + Multi-Agent

**How They Work Together:**
- Subagents share the same working memory (project-scoped)
- All agents read/write to the same working memory instance
- Orchestrator ensures consistent access

**Implementation:**
```python
# When spawning subagent
subagent_id, relationship = await AgentOrchestrator.spawn_subagent(
    parent_agent_id=parent_id,
    parent_canvas=canvas,
    task_description=task,
    shared_working_memory_id=working_memory_id  # Shared!
)
```

### 2. Working Memory + Code Execution

**How They Work Together:**
- Code executor can learn from past executions in working memory
- Successful code executions are saved to working memory
- Future executions can reference past patterns

**Implementation:**
```python
# Get context from working memory
context = await code_exec._get_context_from_working_memory(
    project_id=project_id,
    code_intent="data processing"
)

# Execute with context
result = await code_exec.execute_with_refinement(
    code=code,
    context=context
)

# Save successful execution
await code_exec._save_execution_to_working_memory(
    project_id=project_id,
    code=code,
    result=result
)
```

### 3. Telegram Bot + All Features

**How They Work Together:**
- Telegram bot is a client to all existing features
- Uses existing agent execution endpoints
- Supports all agent capabilities (multi-agent, code exec, etc.)

**Implementation:**
```python
# Telegram receives message
# Maps to RAGFlow user
# Executes agent (which may use all features)
result = await execute_agent_for_telegram(
    canvas_id=agent_id,
    session_id=session_id,
    user_input=message,
    tenant_id=user_id
)
# Response includes results from all integrated features
```

### 4. Multi-Agent + Code Execution

**How They Work Together:**
- Subagents can execute code independently
- Results are aggregated by orchestrator
- Code executions update shared working memory

**Implementation:**
```python
# Subagent executes code
code_result = await code_exec.execute_with_refinement(
    code=code,
    context={"project_id": project_id}
)

# Result saved to shared working memory
# Other agents can see it
```

## Data Flow: Complete User Interaction

### Scenario: User asks complex question via Telegram

```
1. Telegram User sends: "Analyze this codebase and create a report"

2. Telegram Bot:
   - Receives message
   - Maps Telegram user → RAGFlow user
   - Gets/creates session
   - Identifies agent

3. Agent Execution:
   - Main agent receives query
   - Determines: needs subagents
   - Spawns 3 subagents (code analysis, docs, testing)

4. Context Assembly (for each agent):
   - Working Memory: Project state, recent changes
   - RAG: Codebase documentation, specs
   - Long-term Memory: Past analysis patterns

5. Subagent Execution:
   - SubAgent1: Analyzes code (uses code executor)
   - SubAgent2: Generates docs
   - SubAgent3: Creates tests
   - All: Update shared working memory

6. Result Aggregation:
   - Orchestrator collects results
   - Main agent synthesizes report
   - Updates working memory with final report

7. Response:
   - Main agent returns comprehensive report
   - Telegram bot formats response
   - User receives formatted report
```

## Storage Separation

No conflicts because each feature uses separate storage:

| Feature | Storage Index | Scope | Purpose |
|---------|--------------|--------|---------|
| RAG | `kb_{tenant_id}` | Knowledge base | Static documents |
| Long-term Memory | `memory_{tenant_id}` | Agent/User | Historical interactions |
| Working Memory | `working_memory_{project_id}` | Project | Active project state |
| Agent Relationships | `agent_relationships` table | Agent pairs | Multi-agent coordination |
| Telegram Users | `telegram_users` table | User mapping | Telegram integration |

## Configuration Example

### Complete Agent DSL with All Features

```json
{
  "title": "Advanced Project Agent",
  "project_id": "project_123",
  "components": {
    "main_agent": {
      "type": "agent",
      "param": {
        "spawn_subagents": true,
        "max_subagents": 5,
        "subagent_strategy": "parallel"
      }
    },
    "code_executor": {
      "type": "execute_code",
      "param": {
        "enable_iteration": true,
        "max_iterations": 5,
        "project_mode": true,
        "learn_from_memory": true
      }
    }
  },
  "retrieval": [
    {
      "dataset_ids": ["kb_123"],
      "top_k": 10
    }
  ],
  "memory": [
    "memory_456",  // Long-term memory
    "working_memory_project_123"  // Working memory (auto-added if project_id set)
  ]
}
```

## Backward Compatibility

### All Features Are Opt-In

1. **Working Memory**: Only used when `project_id` is set
2. **Multi-Agent**: Only when `spawn_subagents=true`
3. **Enhanced Code Exec**: Only when `enable_iteration=true`
4. **Telegram Bot**: Completely separate, no impact on web UI

### Migration Path

1. **Phase 1**: Deploy database changes (nullable fields, new tables)
2. **Phase 2**: Deploy service layers (no impact until used)
3. **Phase 3**: Integrate with agent system (opt-in via DSL)
4. **Phase 4**: Enable Telegram bot (separate deployment)

## Testing Strategy

### Integration Tests

Test feature combinations:

1. **Working Memory + Multi-Agent**: Subagents sharing working memory
2. **Working Memory + Code Exec**: Code learning from memory
3. **Telegram + All Features**: End-to-end via Telegram
4. **Multi-Agent + Code Exec**: Parallel code execution
5. **All Features**: Complete workflow

## Performance Considerations

### Working Memory

- Indexed by `project_id` for fast queries
- Separate index per project (scalable)
- Can be archived when project completes

### Multi-Agent

- Parallel execution for performance
- Shared working memory reduces duplication
- Result aggregation is efficient

### Code Execution

- Iterative refinement adds latency but improves success rate
- Working memory caching reduces redundant executions
- Project mode supports complex workflows

## Security Considerations

1. **Working Memory**: Project-scoped access control
2. **Multi-Agent**: Parent agent controls subagent creation
3. **Telegram Bot**: User authentication and mapping
4. **Code Execution**: Sandbox isolation maintained

## Next Steps

1. Review integration points
2. Implement feature combinations
3. Integration testing
4. Performance testing
5. Security review
6. Documentation updates

