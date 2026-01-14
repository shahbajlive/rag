# Data Flow Design

## Overview

This document details the data flows for all features, showing how data moves through the system from user input to response.

## Table of Contents

1. [Working Memory Data Flow](#working-memory-data-flow)
2. [Telegram Bot Data Flow](#telegram-bot-data-flow)
3. [Multi-Agent Data Flow](#multi-agent-data-flow)
4. [Enhanced Code Execution Data Flow](#enhanced-code-execution-data-flow)
5. [Complete Integrated Flow](#complete-integrated-flow)

---

## Working Memory Data Flow

### Save to Working Memory

```mermaid
sequenceDiagram
    participant Agent
    participant MessageComp
    participant WorkingMemSvc
    participant LLM
    participant Embedding
    participant VectorStore
    
    Agent->>MessageComp: Generate response
    MessageComp->>WorkingMemSvc: save_to_working_memory(project_id, message_dict)
    WorkingMemSvc->>WorkingMemSvc: Get working memory by project_id
    WorkingMemSvc->>LLM: Extract content (if not RAW)
    LLM-->>WorkingMemSvc: Extracted content
    WorkingMemSvc->>Embedding: Generate embeddings
    Embedding-->>WorkingMemSvc: Vector embeddings
    WorkingMemSvc->>VectorStore: Store in working_memory_{project_id}
    VectorStore-->>WorkingMemSvc: Success
    WorkingMemSvc-->>MessageComp: Saved
    MessageComp-->>Agent: Continue
```

### Query Working Memory

```mermaid
sequenceDiagram
    participant Agent
    participant ContextAssembler
    participant WorkingMemSvc
    participant VectorStore
    
    Agent->>ContextAssembler: Assemble context(query)
    ContextAssembler->>WorkingMemSvc: query_working_memory(project_id, query, top_k=5)
    WorkingMemSvc->>VectorStore: Semantic search in working_memory_{project_id}
    VectorStore-->>WorkingMemSvc: Top-K relevant messages
    WorkingMemSvc-->>ContextAssembler: Results
    ContextAssembler->>ContextAssembler: Combine with RAG + Long-term Memory
    ContextAssembler-->>Agent: Complete context
```

---

## Telegram Bot Data Flow

### Message Reception and Processing

```mermaid
sequenceDiagram
    participant TelegramUser
    participant TelegramAPI
    participant RAGFlowWebhook
    participant TelegramService
    participant AgentSystem
    participant FormatUtils
    participant TelegramAPI
    
    TelegramUser->>TelegramAPI: Send message
    TelegramAPI->>RAGFlowWebhook: POST /telegram/webhook
    RAGFlowWebhook->>TelegramService: get_or_create_user(telegram_user_id)
    TelegramService-->>RAGFlowWebhook: TelegramUser
    RAGFlowWebhook->>TelegramService: get_or_create_session(telegram_user_id)
    TelegramService-->>RAGFlowWebhook: TelegramSession
    RAGFlowWebhook->>AgentSystem: execute_agent(canvas_id, session_id, query)
    AgentSystem->>AgentSystem: Execute agent (with all features)
    AgentSystem-->>RAGFlowWebhook: Response
    RAGFlowWebhook->>FormatUtils: format_telegram_message(response)
    FormatUtils-->>RAGFlowWebhook: Formatted text
    RAGFlowWebhook->>TelegramAPI: POST sendMessage
    TelegramAPI-->>TelegramUser: Response
```

### User Mapping Flow

```mermaid
sequenceDiagram
    participant TelegramAPI
    participant RAGFlowWebhook
    participant TelegramService
    participant UserService
    participant DB
    
    TelegramAPI->>RAGFlowWebhook: Webhook (with user info)
    RAGFlowWebhook->>TelegramService: get_or_create_user(telegram_user_id, ...)
    TelegramService->>DB: SELECT telegram_users WHERE telegram_user_id = ?
    alt User exists
        DB-->>TelegramService: TelegramUser
        TelegramService->>DB: UPDATE last_active
    else User not found
        DB-->>TelegramService: None
        TelegramService->>UserService: Create/get RAGFlow user
        UserService-->>TelegramService: ragflow_user_id
        TelegramService->>DB: INSERT telegram_users
        DB-->>TelegramService: New TelegramUser
    end
    TelegramService-->>RAGFlowWebhook: TelegramUser
```

---

## Multi-Agent Data Flow

### Spawning Subagents

```mermaid
sequenceDiagram
    participant MainAgent
    participant AgentOrchestrator
    participant CanvasService
    participant DB
    participant SubAgent1
    participant SubAgent2
    participant WorkingMem
    
    MainAgent->>AgentOrchestrator: coordinate_agents(queries)
    AgentOrchestrator->>AgentOrchestrator: Analyze: needs 2 subagents
    AgentOrchestrator->>CanvasService: Get parent canvas
    CanvasService-->>AgentOrchestrator: Canvas
    AgentOrchestrator->>AgentOrchestrator: Create subagent DSLs
    AgentOrchestrator->>CanvasService: Save subagent 1
    AgentOrchestrator->>CanvasService: Save subagent 2
    AgentOrchestrator->>DB: Create agent_relationships
    DB-->>AgentOrchestrator: Relationships created
    
    par Parallel Execution
        AgentOrchestrator->>SubAgent1: Execute(query1)
        SubAgent1->>WorkingMem: Read/Write
        SubAgent1-->>AgentOrchestrator: Result1
    and
        AgentOrchestrator->>SubAgent2: Execute(query2)
        SubAgent2->>WorkingMem: Read/Write
        SubAgent2-->>AgentOrchestrator: Result2
    end
    
    AgentOrchestrator->>AgentOrchestrator: Aggregate results
    AgentOrchestrator-->>MainAgent: Aggregated result
```

### Subagent Execution with Shared Context

```mermaid
sequenceDiagram
    participant Orchestrator
    participant SubAgent
    participant WorkingMem
    participant RAG
    participant LongTermMem
    participant LLM
    
    Orchestrator->>SubAgent: Execute(query, shared_context)
    SubAgent->>WorkingMem: Query project context
    WorkingMem-->>SubAgent: Project state
    SubAgent->>RAG: Retrieve docs
    RAG-->>SubAgent: Knowledge chunks
    SubAgent->>LongTermMem: Retrieve patterns
    LongTermMem-->>SubAgent: Historical patterns
    SubAgent->>SubAgent: Assemble context (priority order)
    SubAgent->>LLM: Generate response
    LLM-->>SubAgent: Response
    SubAgent->>WorkingMem: Update project state
    SubAgent-->>Orchestrator: Result
```

---

## Enhanced Code Execution Data Flow

### Iterative Refinement Flow

```mermaid
sequenceDiagram
    participant Agent
    participant CodeExec
    participant Sandbox
    participant Refiner
    participant LLM
    participant WorkingMem
    
    Agent->>CodeExec: execute_with_refinement(code, max_iterations=3)
    
    loop Iteration 1 to max_iterations
        CodeExec->>Sandbox: Execute code
        Sandbox-->>CodeExec: Result/Error
        
        alt Success
            CodeExec->>WorkingMem: Save successful execution
            CodeExec-->>Agent: Success result
        else Error
            CodeExec->>Refiner: refine_code(code, error)
            Refiner->>WorkingMem: Get past executions
            WorkingMem-->>Refiner: Context
            Refiner->>LLM: Generate improved code
            LLM-->>Refiner: Refined code
            Refiner-->>CodeExec: Improved code
            CodeExec->>CodeExec: Update code for next iteration
        end
    end
    
    CodeExec-->>Agent: Final result (success or failure)
```

### Learning from Working Memory

```mermaid
sequenceDiagram
    participant CodeExec
    participant WorkingMem
    participant LLM
    participant Sandbox
    
    CodeExec->>WorkingMem: query_working_memory("code execution data processing")
    WorkingMem-->>CodeExec: Past code executions
    
    CodeExec->>CodeExec: Analyze past patterns
    CodeExec->>LLM: Generate code (with context from memory)
    LLM-->>CodeExec: Generated code
    CodeExec->>Sandbox: Execute code
    Sandbox-->>CodeExec: Result
    
    alt Success
        CodeExec->>WorkingMem: Save execution pattern
    end
```

---

## Complete Integrated Flow

### End-to-End: Telegram User → Complex Agent Response

```mermaid
sequenceDiagram
    participant User
    participant Telegram
    participant Webhook
    participant MainAgent
    participant Orchestrator
    participant SubAgent1
    participant SubAgent2
    participant CodeExec
    participant WorkingMem
    participant RAG
    participant LongTermMem
    
    User->>Telegram: "Analyze codebase and create report"
    Telegram->>Webhook: Webhook
    Webhook->>Webhook: Map user, get session
    Webhook->>MainAgent: Execute agent
    
    MainAgent->>MainAgent: Analyze: needs subagents
    MainAgent->>Orchestrator: coordinate_agents([code_analysis, docs, tests])
    
    Orchestrator->>Orchestrator: Spawn 2 subagents
    
    par SubAgent1: Code Analysis
        Orchestrator->>SubAgent1: Execute
        SubAgent1->>WorkingMem: Query project context
        WorkingMem-->>SubAgent1: Context
        SubAgent1->>RAG: Query codebase docs
        RAG-->>SubAgent1: Docs
        SubAgent1->>CodeExec: Analyze code
        CodeExec->>WorkingMem: Get past analyses
        WorkingMem-->>CodeExec: Patterns
        CodeExec-->>SubAgent1: Analysis result
        SubAgent1->>WorkingMem: Save analysis
        SubAgent1-->>Orchestrator: Result1
    and SubAgent2: Documentation
        Orchestrator->>SubAgent2: Execute
        SubAgent2->>WorkingMem: Query project context
        WorkingMem-->>SubAgent2: Context
        SubAgent2->>RAG: Query docs
        RAG-->>SubAgent2: Docs
        SubAgent2->>LongTermMem: Query past docs
        LongTermMem-->>SubAgent2: Patterns
        SubAgent2->>WorkingMem: Save docs
        SubAgent2-->>Orchestrator: Result2
    end
    
    Orchestrator->>Orchestrator: Aggregate results
    Orchestrator-->>MainAgent: Aggregated report
    MainAgent->>WorkingMem: Save final report
    MainAgent-->>Webhook: Response
    Webhook->>Telegram: Format & send
    Telegram-->>User: Comprehensive report
```

### Context Assembly Priority Flow

```mermaid
graph TD
    Start[Agent Query] --> CheckWM{Working Memory<br/>Available?}
    CheckWM -->|Yes| QueryWM[Query Working Memory<br/>top_k=5]
    CheckWM -->|No| CheckRAG{RAG<br/>Configured?}
    
    QueryWM --> GetWM[Get Project Context]
    GetWM --> CheckRAG
    
    CheckRAG -->|Yes| QueryRAG[Query RAG<br/>top_k=10]
    CheckRAG -->|No| CheckMem{Long-term Memory<br/>Configured?}
    
    QueryRAG --> GetRAG[Get Knowledge Chunks]
    GetRAG --> CheckMem
    
    CheckMem -->|Yes| QueryMem[Query Long-term Memory<br/>top_k=5]
    CheckMem -->|No| Assemble[Assemble Context]
    
    QueryMem --> GetMem[Get Historical Patterns]
    GetMem --> Assemble
    
    Assemble --> Priority[Priority Order:<br/>1. Working Memory<br/>2. RAG<br/>3. Long-term Memory]
    Priority --> LLM[Pass to LLM]
    LLM --> Response[Generate Response]
```

## Data Storage Flow

### Working Memory Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Created: Project starts
    Created --> Active: Messages saved
    Active --> Active: More messages
    Active --> Compressing: Threshold reached
    Compressing --> Archived: Compressed
    Archived --> [*]: Project ends
    Active --> Archived: Project completes
```

### Multi-Agent Relationship Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Pending: Spawn subagent
    Pending --> Running: Execute
    Running --> Completed: Success
    Running --> Failed: Error
    Completed --> [*]: Result returned
    Failed --> [*]: Error handled
```

## Error Handling Flows

### Telegram Bot Error Handling

```mermaid
graph TD
    Start[Telegram Message] --> Validate{Valid?}
    Validate -->|No| Error1[Return Error Message]
    Validate -->|Yes| MapUser{User<br/>Mapped?}
    MapUser -->|No| CreateUser[Create User]
    CreateUser --> ExecuteAgent
    MapUser -->|Yes| ExecuteAgent[Execute Agent]
    ExecuteAgent --> Success{Success?}
    Success -->|Yes| Format[Format Response]
    Success -->|No| Error2[Format Error]
    Format --> Send[Send to Telegram]
    Error1 --> Send
    Error2 --> Send
    Send --> End[End]
```

### Code Execution Error Handling

```mermaid
graph TD
    Start[Execute Code] --> Execute[Run in Sandbox]
    Execute --> Success{Success?}
    Success -->|Yes| Save[Save to Working Memory]
    Success -->|No| CheckIter{Iterations<br/>Left?}
    CheckIter -->|Yes| Analyze[Analyze Error]
    Analyze --> Refine[Refine Code]
    Refine --> Execute
    CheckIter -->|No| ReturnError[Return Error]
    Save --> ReturnSuccess[Return Success]
    ReturnError --> End[End]
    ReturnSuccess --> End
```

## Performance Optimization Flows

### Caching Strategy

```mermaid
graph LR
    Query[Query] --> Cache{In Cache?}
    Cache -->|Yes| ReturnCache[Return Cached]
    Cache -->|No| Execute[Execute Query]
    Execute --> StoreCache[Store in Cache]
    StoreCache --> ReturnResult[Return Result]
    ReturnCache --> End[End]
    ReturnResult --> End
```

### Parallel Execution Flow

```mermaid
graph TD
    Start[Main Agent] --> Spawn[Spawn Subagents]
    Spawn --> Parallel[Execute in Parallel]
    Parallel --> Sub1[SubAgent 1]
    Parallel --> Sub2[SubAgent 2]
    Parallel --> Sub3[SubAgent 3]
    Sub1 --> Wait[Wait for All]
    Sub2 --> Wait
    Sub3 --> Wait
    Wait --> Aggregate[Aggregate Results]
    Aggregate --> Return[Return to Main Agent]
```

## Next Steps

1. Review data flows
2. Implement flow optimizations
3. Add monitoring/logging points
4. Performance testing
5. Error scenario testing

