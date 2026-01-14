# Working Memory Design

## Overview

Working Memory is a project-scoped memory layer that maintains active project state, intermediate results, and shared context during project execution. It complements RAG (static knowledge) and Long-term Memory (historical interactions) by providing a short-term, project-specific context layer.

## Problem Statement

### Current State

RAGFlow currently has:
- **RAG**: For static knowledge bases (documents) - KB-wide, permanent
- **Memory**: For agent interactions (episodic, semantic, procedural) - Agent/user-wide, configurable lifespan

### Missing Capability

**Project-Wise Working Memory** that is:
- **Project-scoped**: Shared across multiple agents working on the same project
- **Short-term**: Active during project execution, can be compressed/archived
- **Context-aware**: Maintains project state, intermediate results, shared context
- **High-priority**: Most relevant context for current project work

## Project Definition

### What is a Project?

A **Project** is a logical grouping of agents working together on a related task. Based on the multi-agent cooperation design, projects enable:

- **Multi-Agent Coordination**: Multiple agents (main + subagents) share the same `project_id`
- **Shared Working Memory**: All agents in a project read/write to the same working memory
- **Project-Scoped Context**: Working memory maintains active project state across all agents

### Project Types

- **Single Agent Project**: A Canvas/Agent with `project_id` in DSL (can later spawn subagents)
- **Multi-Agent Project**: Main agent spawns subagents, all share same `project_id`
- **User-Defined Project**: Explicitly created project container for organizing work

### Project ID Format

- Format: UUID string (32 characters)
- Uniqueness: Must be unique within tenant scope
- Scope: Project IDs are tenant-isolated
- Usage: Stored in Canvas DSL as `"project_id": "project_abc123"`

### Project Lifecycle

1. **Creation**: 
   - Explicit: Via API endpoint (future enhancement)
   - Implicit: First agent execution with `project_id` in DSL
   - Multi-Agent: When main agent spawns subagents, they inherit parent's `project_id`
   
2. **Activation**: 
   - Working memory created on first use (lazy initialization)
   - Any agent in project can trigger creation
   
3. **Active Use**: 
   - Multiple agents read/write working memory concurrently
   - Working memory maintains project state across agent interactions
   
4. **Completion**: 
   - Manual: User marks project complete
   - Automatic: All agents finish, project idle for TTL (configurable)
   
5. **Cleanup**: 
   - Archive working memory to long-term memory
   - Delete working memory index (`memory_{project_id}`)
   - Optionally delete project record

## Design Approach

### Strategy: Extend Existing Memory System

**Key Decision**: Extend existing Memory system rather than creating a new system.

**Rationale**:
- Reuses existing Memory infrastructure (storage, retrieval, embedding)
- No new storage system needed
- Leverages existing retrieval mechanisms
- Minimal code changes
- Backward compatible

### Architecture

```mermaid
graph TB
    subgraph "Existing Memory System"
        MemoryDB[(Memory Table)]
        MemoryIdx[memory_tenant_id Index]
    end
    
    subgraph "Working Memory Extension"
        ProjectWM[Project Working Memory]
        ProjectIdx[working_memory_project_id Index]
    end
    
    Agent1[Agent 1] -->|Read/Write| ProjectWM
    Agent2[Agent 2] -->|Read/Write| ProjectWM
    Agent3[Agent 3] -->|Read/Write| ProjectWM
    
    ProjectWM -->|Archive| MemoryDB
    ProjectWM -->|Query| ProjectIdx
    
    RAG[RAG Knowledge Base] -.->|Separate| Agent1
    Memory[Long-term Memory] -.->|Separate| Agent1
```

## Database Schema

### Memory Model Extension

**File**: `api/db/db_models.py`

```python
class Memory(DataBaseModel):
    # ... existing fields ...
    id = CharField(max_length=32, primary_key=True)
    name = CharField(max_length=128, null=False)
    tenant_id = CharField(max_length=32, null=False, index=True)
    memory_type = IntegerField(null=False, default=1, index=True)
    # ... other existing fields ...
    
    # NEW FIELDS
    project_id = CharField(max_length=32, null=True, index=True, 
                          help_text="Project ID for working memory")
    is_working_memory = BooleanField(default=False, index=True, 
                                    help_text="True if this is project working memory")
    
    class Meta:
        db_table = "memory"
```

### Migration SQL

```sql
-- Add new fields to existing memory table
ALTER TABLE memory 
ADD COLUMN project_id VARCHAR(32) NULL,
ADD COLUMN is_working_memory BOOLEAN DEFAULT FALSE;

-- Add indexes for efficient queries
CREATE INDEX idx_memory_project_id ON memory(project_id);
CREATE INDEX idx_memory_is_working_memory ON memory(is_working_memory);
CREATE INDEX idx_memory_project_working ON memory(project_id, is_working_memory) 
WHERE is_working_memory = TRUE;
```

### Storage Index Naming

**Working Memory Index**: `memory_{project_id}`

**Important**: The actual index name follows the existing `MessageService.index_name(uid)` pattern:
- `MessageService.index_name(project_id)` returns `f"memory_{project_id}"`
- This is consistent with regular memory indices (`memory_{tenant_id}`)
- The distinction between regular memory and working memory is made via:
  - `is_working_memory=True` flag in Memory table
  - `project_id` field in Memory table

**Storage Separation**:
- Regular Memory: `memory_{tenant_id}` index, `memory_id` = Memory.id
- Working Memory: `memory_{project_id}` index, `memory_id` = Memory.id (same Memory table)
- Distinction: `is_working_memory=True` flag + `project_id` field in Memory table

- Project-scoped for efficient queries
- Can be archived/deleted when project completes

### Backend-Agnostic Design

**Key Principle**: Working Memory is backend-agnostic and works with any configured vector database.

**Supported Backends**:
- **Elasticsearch**: Default backend, fully supported for `msgStoreConn`
- **Infinity**: Fully supported for `msgStoreConn`
- **OpenSearch**: Supported for `docStoreConn`, `msgStoreConn` support pending
- **OceanBase**: Supported for `docStoreConn`, `msgStoreConn` support pending

**Configuration**:
- Backend selection via `DOC_ENGINE` environment variable or `conf/service_conf.yaml`
- `settings.msgStoreConn` is automatically configured based on `DOC_ENGINE` in `common/settings.py`
- Connection refresh logic adapts to the configured backend (no hardcoding)

**Implementation Details**:
- `MessageService` uses `settings.msgStoreConn` which abstracts the backend
- Retry logic checks `settings.DOC_ENGINE` to refresh the appropriate connection pool
- No backend-specific code paths in working memory service layer

## Service Layer

### Working Memory Service

**File**: `memory/services/working_memory.py` (NEW)

```python
from typing import Optional, List, Dict
from api.db.services.memory_service import MemoryService
from api.db.services.memory_message_service import save_to_memory, query_message
from memory.services.messages import MessageService
from common.misc_utils import get_uuid
from common.time_utils import current_timestamp

class WorkingMemoryService:
    """Service for managing project-scoped working memory."""
    
    @classmethod
    def create_project_working_memory(
        cls, 
        project_id: str, 
        tenant_id: str, 
        name: str,
        embd_id: str,
        llm_id: str,
        memory_type: List[str] = ["raw", "semantic"]
    ) -> tuple[bool, Optional[object]]:
        """
        Create a working memory instance for a project.
        
        Args:
            project_id: Unique project identifier
            tenant_id: Tenant/owner ID
            name: Memory name (e.g., "Project Alpha Working Memory")
            embd_id: Embedding model ID
            llm_id: LLM model ID
            memory_type: List of memory types (raw, semantic, episodic, procedural)
        
        Returns:
            (success: bool, memory_object or error_message)
        """
        # Use existing MemoryService to create memory
        # Set is_working_memory=True and project_id
        memory_name = f"{name} (Working Memory)"
        
        success, result = MemoryService.create_memory(
            tenant_id=tenant_id,
            name=memory_name,
            memory_type=memory_type,
            embd_id=embd_id,
            llm_id=llm_id
        )
        
        if not success:
            return False, result
        
        # Update with working memory flags
        memory = result
        update_dict = {
            "project_id": project_id,
            "is_working_memory": True
        }
        
        MemoryService.update_memory(
            tenant_id=tenant_id,
            memory_id=memory.id,
            update_dict=update_dict
        )
        
        # Create working memory index
        cls._create_working_memory_index(memory, project_id, embd_id)
        
        return True, memory
    
    @classmethod
    def get_project_working_memory(cls, project_id: str, tenant_id: str) -> Optional[object]:
        """
        Retrieve working memory for a project with tenant verification.
        
        Args:
            project_id: Project identifier
            tenant_id: Tenant ID for access control
        
        Returns:
            Memory object or None
        """
        memories, _ = MemoryService.get_by_filter(
            filter_dict={
                "project_id": project_id,
                "is_working_memory": True,
                "tenant_id": tenant_id  # CRITICAL: Tenant isolation
            },
            keywords="",
            page=1,
            page_size=1
        )
        return memories[0] if memories else None
    
    @classmethod
    async def save_to_working_memory(
        cls,
        project_id: str,
        tenant_id: str,
        message_dict: dict
    ) -> tuple[bool, str]:
        """
        Save message to project working memory with concurrency control.
        
        Args:
            project_id: Project identifier
            tenant_id: Tenant ID for access control
            message_dict: {
                "user_id": str,
                "agent_id": str,
                "session_id": str,
                "user_input": str,
                "agent_response": str
            }
        
        Returns:
            (success: bool, message: str)
        """
        from rag.utils.redis_conn import REDIS_CONN
        
        # Acquire distributed lock for write operations
        lock_key = f"working_memory_lock:{project_id}"
        lock = REDIS_CONN.lock(lock_key, timeout=5)
        
        try:
            if not lock.acquire(blocking=True, timeout=2):
                return False, "Could not acquire lock for working memory write"
            
            memory = cls.get_project_working_memory(project_id, tenant_id)
            if not memory:
                # Lazy initialization: create working memory if it doesn't exist
                # This requires additional parameters, so we return error for now
                # In practice, working memory should be created before first use
                return False, f"Working memory not found for project {project_id}"
            
            return await save_to_memory(memory.id, message_dict)
        finally:
            lock.release()
    
    @classmethod
    def query_working_memory(
        cls,
        project_id: str,
        tenant_id: str,
        query: str,
        top_k: int = 5,
        agent_ids: Optional[List[str]] = None
    ) -> List[Dict]:
        """
        Query working memory for project context.
        
        Args:
            project_id: Project identifier
            tenant_id: Tenant ID for access control
            query: Search query
            top_k: Number of results to return
            agent_ids: Optional filter by agent IDs
        
        Returns:
            List of relevant messages
        """
        memory = cls.get_project_working_memory(project_id, tenant_id)
        if not memory:
            return []
        
        filter_dict = {
            "memory_id": memory.id,
            "agent_id": agent_ids if agent_ids else None
        }
        
        params = {
            "query": query,
            "top_k": top_k,
            "page": 1,
            "page_size": top_k
        }
        
        return query_message(filter_dict, params)
    
    @classmethod
    def _create_working_memory_index(cls, memory, project_id: str, embd_id: str):
        """Create vector index for working memory.
        
        Args:
            memory: Memory object (already created)
            project_id: Project identifier
            embd_id: Embedding model ID
        
        Note: This method is backend-agnostic and works with any configured DOC_ENGINE
        (Elasticsearch, Infinity, OpenSearch, OceanBase). The MessageService uses
        settings.msgStoreConn which is configured based on DOC_ENGINE in settings.py.
        """
        from api.db.services.llm_service import LLMBundle
        from common.constants import LLMType
        
        # Get embedding model to determine vector size
        # Use memory.tenant_id for proper tenant-scoped LLM configuration
        llm_bundle = LLMBundle(tenant_id=memory.tenant_id, llm_type=LLMType.EMBEDDING, llm_name=embd_id)
        
        # Get vector size by encoding a sample text
        sample_embeddings, _ = llm_bundle.encode(["test"])
        vector_size = len(sample_embeddings[0])
        
        # uid = project_id (creates index: memory_{project_id})
        # memory_id = memory.id (the Memory table record ID, used in document IDs)
        # Retry logic with backend-agnostic connection refresh
        max_retries = 5
        for attempt in range(max_retries):
            try:
                MessageService.create_index(
                    uid=project_id,  # Creates index: memory_{project_id}
                    memory_id=memory.id,  # Memory table ID (e.g., "mem_abc123")
                    vector_size=vector_size
                )
                return  # Success
            except Exception as e:
                # On retry, refresh connection pool based on configured DOC_ENGINE
                if attempt > 0:
                    from common import settings
                    doc_engine = settings.DOC_ENGINE.lower()
                    if doc_engine == "infinity":
                        from common.doc_store.infinity_conn_pool import INFINITY_CONN
                        INFINITY_CONN.refresh_conn_pool()
                    elif doc_engine == "elasticsearch":
                        from common.doc_store.es_conn_pool import ES_CONN
                        ES_CONN.refresh_conn()
                    # OpenSearch and OceanBase refresh logic can be added when supported
                
                # Retry on transient errors with exponential backoff
                if attempt < max_retries - 1:
                    import time
                    time.sleep(1.0 * (attempt + 1))
                    continue
                raise  # Re-raise if all retries exhausted
    
    @classmethod
    def archive_working_memory(cls, project_id: str) -> tuple[bool, str]:
        """
        Archive working memory to long-term memory.
        Compresses and moves working memory content to regular memory.
        
        Args:
            project_id: Project identifier
        
        Returns:
            (success: bool, message: str)
        """
        # TODO: Implement compression and archival logic
        # 1. Retrieve all working memory messages
        # 2. Summarize/compress using LLM
        # 3. Create long-term memory entry
        # 4. Delete working memory index
        pass
```

## Integration with Agent System

### DSL Schema Integration

**DSL Structure with Project ID**:

```json
{
  "components": { ... },
  "history": [],
  "path": ["begin"],
  "retrieval": { "chunks": [], "doc_aggs": [] },
  "globals": {
    "sys.query": "",
    "sys.user_id": "tenant_123",
    "sys.conversation_turns": 0,
    "sys.files": []
  },
  "project_id": "project_abc123",  // NEW: Project identifier
  "memory": ["memory_id_1", "memory_id_2"]  // Long-term memory IDs
}
```

**Multi-Agent Project**:
- Main agent DSL: Contains `project_id`
- Subagent DSLs: Inherit same `project_id` from parent (via AgentOrchestrator)
- All agents share same working memory via `project_id`

**Backward Compatibility**:
- If `project_id` not present: Working memory not used (graceful degradation)
- Existing DSLs continue to work without modification
- Project ID can be added to DSL via Canvas update API

### Canvas Integration

**File**: `agent/canvas.py` (MODIFY)

```python
class Canvas(Graph):
    def __init__(self, dsl: str, tenant_id=None, task_id=None, canvas_id=None):
        # ... existing initialization ...
        self.dsl = json.loads(dsl) if isinstance(dsl, str) else dsl
        self.project_id = self.dsl.get("project_id")  # NEW: Project ID from DSL
        self.working_memory_id = None  # NEW: Working memory ID
    
    def load(self):
        super().load()
        # ... existing load logic ...
        
        # NEW: Load working memory if project_id exists
        if self.project_id:
            from memory.services.working_memory import WorkingMemoryService
            working_memory = WorkingMemoryService.get_project_working_memory(
                project_id=self.project_id,
                tenant_id=self._tenant_id
            )
            if working_memory:
                self.working_memory_id = working_memory.id
                # Add to memory list if not already present
                if self.working_memory_id not in self.memory:
                    self.memory.append(self.working_memory_id)
```

### Agent Component Integration

**File**: `agent/component/message.py` (MODIFY)

```python
class Message(ComponentBase):
    # ... existing code ...
    
    async def _save_to_working_memory(self, message_dict: dict):
        """Save message to working memory if project_id exists."""
        if hasattr(self.canvas, 'project_id') and self.canvas.project_id:
            from memory.services.working_memory import WorkingMemoryService
            await WorkingMemoryService.save_to_working_memory(
                project_id=self.canvas.project_id,
                tenant_id=self.canvas._tenant_id,
                message_dict=message_dict
            )
```

## Context Assembly Priority

### Priority Order

When assembling context for agent execution:

1. **Working Memory** (Highest Priority)
   - Most recent project context
   - Active project state
   - Current session information

2. **RAG** (Medium Priority)
   - Static knowledge base documents
   - Authoritative documentation
   - Ground truth information

3. **Long-term Memory** (Lower Priority)
   - Historical patterns
   - Past solutions
   - Learned behaviors

### Implementation

**File**: `agent/component/agent_with_tools.py` (MODIFY)

```python
class AgentParam(LLMParam, ToolParamBase):
    # ... existing code ...
    
    async def _assemble_context(self, query: str) -> str:
        """Assemble context from multiple sources with priority."""
        context_parts = []
        
        # 1. Working Memory (Highest Priority)
        if hasattr(self.canvas, 'project_id') and self.canvas.project_id:
            from memory.services.working_memory import WorkingMemoryService
            working_mem_results = WorkingMemoryService.query_working_memory(
                project_id=self.canvas.project_id,
                tenant_id=self.canvas._tenant_id,
                query=query,
                top_k=5
            )
            if working_mem_results:
                context_parts.append("=== Project Working Memory ===")
                context_parts.extend([r["content"] for r in working_mem_results])
        
        # 2. RAG Retrieval (Medium Priority)
        if self.canvas.retrieval:
            # Existing RAG retrieval logic
            rag_results = await self._retrieve_rag(query)
            if rag_results:
                context_parts.append("=== Knowledge Base ===")
                context_parts.extend(rag_results)
        
        # 3. Long-term Memory (Lower Priority)
        if self.canvas.memory:
            # Existing memory retrieval logic
            memory_results = await self._retrieve_memory(query)
            if memory_results:
                context_parts.append("=== Historical Memory ===")
                context_parts.extend(memory_results)
        
        return "\n\n".join(context_parts)
```

## Data Flow

### Save to Working Memory

```
Agent Response Generated
    ↓
Check: project_id exists?
    ↓ YES
WorkingMemoryService.save_to_working_memory()
    ↓
Extract content (LLM extraction if not RAW)
    ↓
Generate embeddings
    ↓
Store in memory_{project_id} index
    ↓
Update project state
```

### Query Working Memory

```
Agent Query Received
    ↓
Assemble Context (Priority Order)
    ↓
1. Query Working Memory (project_id, query, top_k=5)
    ↓
2. Query RAG (knowledge_base_ids, query)
    ↓
3. Query Long-term Memory (agent_id, session_id, query)
    ↓
Combine Results (Working Memory first)
    ↓
Pass to LLM for generation
```

## API Endpoints

### New Endpoints

**File**: `api/apps/memories_app.py` (MODIFY)

```python
@manager.route('/working_memory', methods=['POST'])
@login_required
@validate_request("project_id", "name", "embd_id", "llm_id")
async def create_working_memory():
    """Create working memory for a project."""
    req = await get_request_json()
    from memory.services.working_memory import WorkingMemoryService
    
    success, result = WorkingMemoryService.create_project_working_memory(
        project_id=req["project_id"],
        tenant_id=current_user.id,
        name=req["name"],
        embd_id=req["embd_id"],
        llm_id=req["llm_id"],
        memory_type=req.get("memory_type", ["raw", "semantic"])
    )
    
    if success:
        return get_json_result(data=result.to_dict())
    return get_json_result(code=RetCode.SERVER_ERROR, message=result)

@manager.route('/working_memory/<project_id>', methods=['GET'])
@login_required
async def get_working_memory(project_id: str):
    """Get working memory for a project."""
    from memory.services.working_memory import WorkingMemoryService
    
    memory = WorkingMemoryService.get_project_working_memory(
        project_id=project_id,
        tenant_id=current_user.id
    )
    if not memory:
        return get_json_result(code=RetCode.NOT_FOUND, 
                             message=f"Working memory not found for project {project_id}")
    
    return get_json_result(data=memory.to_dict())

@manager.route('/working_memory/<project_id>/query', methods=['POST'])
@login_required
@validate_request("query")
async def query_working_memory(project_id: str):
    """Query working memory for project context."""
    req = await get_request_json()
    from memory.services.working_memory import WorkingMemoryService
    
    results = WorkingMemoryService.query_working_memory(
        project_id=project_id,
        tenant_id=current_user.id,
        query=req["query"],
        top_k=req.get("top_k", 5),
        agent_ids=req.get("agent_ids")
    )
    
    return get_json_result(data=results)

@manager.route('/working_memory/<project_id>/messages', methods=['GET'])
@login_required
async def list_working_memory_messages(project_id: str):
    """List messages in working memory (Agent Zero style viewer)."""
    from memory.services.working_memory import WorkingMemoryService
    from memory.services.messages import MessageService
    
    memory = WorkingMemoryService.get_project_working_memory(
        project_id=project_id,
        tenant_id=current_user.id
    )
    if not memory:
        return get_json_result(code=RetCode.NOT_FOUND, 
                             message=f"Working memory not found for project {project_id}")
    
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("page_size", 50))
    agent_id = request.args.get("agent_id")
    session_id = request.args.get("session_id")
    message_type = request.args.get("message_type")
    
    # Use MessageService.list_message for pagination
    agent_ids = [agent_id] if agent_id else None
    result = MessageService.list_message(
        uid=project_id,
        memory_id=memory.id,
        agent_ids=agent_ids,
        keywords=session_id,
        page=page,
        page_size=page_size
    )
    
    return get_json_result(data=result)

@manager.route('/working_memory/<project_id>/messages/<message_id>', methods=['PUT'])
@login_required
@validate_request("content")
async def update_working_memory_message(project_id: str, message_id: str):
    """Update a message in working memory."""
    from memory.services.working_memory import WorkingMemoryService
    from memory.services.messages import MessageService
    
    memory = WorkingMemoryService.get_project_working_memory(
        project_id=project_id,
        tenant_id=current_user.id
    )
    if not memory:
        return get_json_result(code=RetCode.NOT_FOUND, 
                             message=f"Working memory not found for project {project_id}")
    
    req = await get_request_json()
    update_dict = {
        "content": req["content"]
    }
    if "message_type" in req:
        update_dict["message_type"] = req["message_type"]
    
    MessageService.update_message(
        condition={"message_id": message_id},
        update_dict=update_dict,
        uid=project_id,
        memory_id=memory.id
    )
    
    return get_json_result(data={"message": "Updated successfully"})

@manager.route('/working_memory/<project_id>/messages/<message_id>', methods=['DELETE'])
@login_required
async def delete_working_memory_message(project_id: str, message_id: str):
    """Delete a message from working memory."""
    from memory.services.working_memory import WorkingMemoryService
    from memory.services.messages import MessageService
    
    memory = WorkingMemoryService.get_project_working_memory(
        project_id=project_id,
        tenant_id=current_user.id
    )
    if not memory:
        return get_json_result(code=RetCode.NOT_FOUND, 
                             message=f"Working memory not found for project {project_id}")
    
    MessageService.delete_message(
        condition={"message_id": message_id},
        uid=project_id,
        memory_id=memory.id
    )
    
    return get_json_result(data={"message": "Deleted successfully"})

@manager.route('/working_memory/<project_id>/messages/manual', methods=['POST'])
@login_required
@validate_request("content")
async def add_manual_working_memory_entry(project_id: str):
    """Add manual entry to working memory."""
    from memory.services.working_memory import WorkingMemoryService
    
    req = await get_request_json()
    message_dict = {
        "user_id": current_user.id,
        "agent_id": req.get("agent_id", "manual"),
        "session_id": req.get("session_id", "manual_session"),
        "user_input": "",
        "agent_response": req["content"]
    }
    
    success, result = await WorkingMemoryService.save_to_working_memory(
        project_id=project_id,
        tenant_id=current_user.id,
        message_dict=message_dict
    )
    
    if success:
        return get_json_result(data={"message": "Entry added successfully"})
    return get_json_result(code=RetCode.SERVER_ERROR, message=result)
```

## Error Handling Strategy

### Failure Modes

1. **Working Memory Not Found**
   - Behavior: Auto-create if project_id exists (lazy initialization) - requires additional params
   - Fallback: Log warning, continue without working memory
   - Error: Return empty list for queries, False for saves

2. **Index Creation Failure**
   - Behavior: Retry with exponential backoff (3 attempts)
   - Fallback: Return error, don't create memory
   - Error: Log error, return False from create_project_working_memory

3. **Save Failure**
   - Behavior: Retry once, log error
   - Fallback: Continue execution, working memory may be incomplete
   - Error: Return False with error message

4. **Query Failure**
   - Behavior: Return empty list, log error
   - Fallback: Continue with RAG and long-term memory only
   - Error: Log error, return empty list

5. **Lock Acquisition Failure**
   - Behavior: Retry with timeout (2 seconds)
   - Fallback: Return error if lock cannot be acquired
   - Error: Return False with "Could not acquire lock" message

### Error Response Format

```json
{
  "code": 500,
  "message": "Working memory index creation failed: ...",
  "data": null
}
```

## Access Control

### Tenant Isolation

- All working memory operations must verify `tenant_id` matches `project_id` owner
- Projects are tenant-scoped (cannot access other tenant's projects)
- API endpoints automatically filter by current user's tenant
- `get_project_working_memory()` requires `tenant_id` parameter

### Implementation

All service methods require `tenant_id` parameter:
- `get_project_working_memory(project_id, tenant_id)`
- `save_to_working_memory(project_id, tenant_id, message_dict)`
- `query_working_memory(project_id, tenant_id, query, ...)`

Database queries filter by both `project_id` and `tenant_id` to ensure isolation.

## Working Memory Lifecycle

### Creation Strategy: Lazy Initialization

Working memory is created automatically on first use:

1. Agent execution with `project_id` in DSL
2. First `save_to_working_memory()` call
3. First `query_working_memory()` call

**Benefits**:
- No upfront setup required
- Projects without working memory don't create unused resources
- Automatic cleanup of unused projects

**Note**: Currently, lazy initialization requires explicit creation with all parameters. Future enhancement: auto-create with default settings.

### Cleanup Strategy

1. **Manual Cleanup**: User deletes project or working memory
2. **Automatic Cleanup**: 
   - Project idle for TTL (configurable, default: 30 days)
   - Archive working memory before deletion
3. **Orphaned Memory**: 
   - Periodic job to find orphaned working memories
   - Archive and clean up

## Concurrency Control

### Write Locking

Use Redis distributed lock for write operations to prevent race conditions when multiple agents write simultaneously:

```python
from rag.utils.redis_conn import REDIS_CONN

lock_key = f"working_memory_lock:{project_id}"
lock = REDIS_CONN.lock(lock_key, timeout=5)

try:
    if lock.acquire(blocking=True, timeout=2):
        # Perform save operation
        return await save_to_memory(memory.id, message_dict)
    else:
        return False, "Could not acquire lock"
finally:
    lock.release()
```

### Read Operations

- No locking needed (eventual consistency acceptable)
- Multiple concurrent reads are safe
- Vector store handles concurrent reads efficiently

## Working Memory UI (Agent Zero Style)

### View Working Memory Messages

**Endpoint**: `GET /api/v1/memories/working_memory/<project_id>/messages`

**Query Parameters**:
- `page`: Page number (default: 1)
- `page_size`: Items per page (default: 50)
- `agent_id`: Filter by agent ID (optional)
- `session_id`: Filter by session ID (optional)
- `message_type`: Filter by type (raw, semantic, episodic, procedural)

**Response**:
```json
{
  "code": 0,
  "data": {
    "message_list": [
      {
        "message_id": 123,
        "message_type": "raw",
        "agent_id": "agent_123",
        "session_id": "session_456",
        "content": "User Input: ...\nAgent Response: ...",
        "valid_at": "2025-01-15T10:30:00Z",
        "extract": [
          {
            "message_type": "semantic",
            "content": "Extracted semantic content..."
          }
        ]
      }
    ],
    "total_count": 150
  }
}
```

### Edit Working Memory Message

**Endpoint**: `PUT /api/v1/memories/working_memory/<project_id>/messages/<message_id>`

**Request Body**:
```json
{
  "content": "Updated content...",
  "message_type": "raw"
}
```

**Response**: Success confirmation

### Delete Working Memory Message

**Endpoint**: `DELETE /api/v1/memories/working_memory/<project_id>/messages/<message_id>`

**Response**: Success confirmation

### Add Manual Entry to Working Memory

**Endpoint**: `POST /api/v1/memories/working_memory/<project_id>/messages/manual`

**Request Body**:
```json
{
  "content": "Manual entry content...",
  "message_type": "raw",
  "agent_id": "manual",
  "session_id": "manual_session"
}
```

**Response**: Created message confirmation

### Frontend Integration

**Component**: `web/src/pages/working-memory/WorkingMemoryViewer.tsx`

**Features**:
- List all messages in working memory with pagination
- Filter by agent, session, type, date
- Edit message content inline
- Delete messages
- Add manual entries
- Search within working memory
- Export working memory content

## Configuration

### Environment Variables

```bash
# Working Memory Configuration
WORKING_MEMORY_MAX_SIZE=5242880  # 5MB default (same as regular memory)
WORKING_MEMORY_COMPRESSION_THRESHOLD=100  # Archive after N messages
WORKING_MEMORY_AUTO_ARCHIVE=True  # Auto-archive when project completes
```

### Settings

**File**: `common/settings.py` (MODIFY)

```python
# Working Memory Settings
WORKING_MEMORY_MAX_SIZE = int(os.environ.get("WORKING_MEMORY_MAX_SIZE", 5242880))
WORKING_MEMORY_COMPRESSION_THRESHOLD = int(
    os.environ.get("WORKING_MEMORY_COMPRESSION_THRESHOLD", 100)
)
WORKING_MEMORY_AUTO_ARCHIVE = os.environ.get(
    "WORKING_MEMORY_AUTO_ARCHIVE", "True"
).lower() == "true"
```

## Testing Strategy

### Unit Tests

**File**: `test/test_working_memory.py` (NEW)

```python
import pytest
from memory.services.working_memory import WorkingMemoryService

class TestWorkingMemoryService:
    def test_create_working_memory(self):
        """Test creating working memory for a project."""
        pass
    
    def test_save_to_working_memory(self):
        """Test saving messages to working memory."""
        pass
    
    def test_query_working_memory(self):
        """Test querying working memory."""
        pass
    
    def test_archive_working_memory(self):
        """Test archiving working memory to long-term memory."""
        pass
```

## Migration & Backward Compatibility

### Backward Compatibility

- Existing memories: `project_id=NULL`, `is_working_memory=FALSE`
- No impact on existing functionality
- New features opt-in (only used when `project_id` is set)

### Migration Path

1. **Phase 1**: Add database fields (nullable, no breaking changes)
2. **Phase 2**: Deploy service layer (no impact until used)
3. **Phase 3**: Integrate with agent system (opt-in via DSL)
4. **Phase 4**: Add API endpoints (new endpoints, no conflicts)

## Next Steps

1. Review database schema changes
2. Implement `WorkingMemoryService`
3. Integrate with Canvas/Agent system
4. Add API endpoints
5. Write unit tests
6. Integration testing with RAG and Memory

