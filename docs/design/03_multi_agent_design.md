# Multi-Agent Cooperation Design

## Overview

Multi-agent cooperation enables agents to spawn subordinate agents for specialized tasks, coordinate multi-agent workflows, and share working memory across agents. This feature is inspired by Agent Zero's ability to spawn subordinate agents.

## Problem Statement

### Current State

RAGFlow agents currently:
- Execute independently
- Cannot spawn subordinate agents
- Cannot coordinate with other agents
- Work in isolation

### Missing Capability

**Multi-Agent Cooperation** that allows:
- Main agents to spawn subordinate agents for specialized tasks
- Agents to coordinate and share context
- Parallel execution of complex workflows
- Result aggregation from multiple agents

## Design Approach

### Strategy: Orchestration Layer

**Key Decision**: Add orchestration layer on top of existing Canvas system.

**Rationale**:
- Reuses existing Canvas execution infrastructure
- No changes to core agent execution
- Agents remain independent and composable
- Easy to enable/disable per agent

### Architecture

```mermaid
graph TB
    MainAgent[Main Agent] -->|Spawn| Orchestrator[Agent Orchestrator]
    Orchestrator -->|Create| SubAgent1[Sub Agent 1]
    Orchestrator -->|Create| SubAgent2[Sub Agent 2]
    Orchestrator -->|Create| SubAgent3[Sub Agent 3]
    
    SubAgent1 -->|Read/Write| SharedWM[Shared Working Memory]
    SubAgent2 -->|Read/Write| SharedWM
    SubAgent3 -->|Read/Write| SharedWM
    
    Orchestrator -->|Coordinate| SubAgent1
    Orchestrator -->|Coordinate| SubAgent2
    Orchestrator -->|Coordinate| SubAgent3
    
    Orchestrator -->|Aggregate| Results[Results]
    Results -->|Return| MainAgent
```

## Database Schema

### Agent Relationships Table

**File**: `api/db/db_models.py` (ADD TO EXISTING)

```python
class AgentRelationship(DataBaseModel):
    """Tracks parent-child relationships between agents."""
    id = CharField(max_length=32, primary_key=True)
    parent_agent_id = CharField(max_length=32, null=False, index=True,
                                help_text="Parent agent/canvas ID")
    child_agent_id = CharField(max_length=32, null=False, index=True,
                              help_text="Child agent/canvas ID")
    relationship_type = CharField(max_length=32, default="subordinate",
                                 help_text="subordinate|peer|coordinator")
    task_description = TextField(null=True,
                                help_text="Task assigned to child agent")
    status = CharField(max_length=32, default="pending",
                      help_text="pending|running|completed|failed|cancelled")
    shared_context = JSONField(null=True,
                              help_text="Shared context/working memory")
    result = JSONField(null=True,
                      help_text="Result from child agent")
    error_message = TextField(null=True,
                             help_text="Error message if failed")
    retry_count = IntegerField(default=0,
                              help_text="Number of retries attempted")
    max_retries = IntegerField(default=3,
                              help_text="Maximum retry attempts")
    timeout_seconds = IntegerField(default=300,
                                  help_text="Execution timeout in seconds")
    token_usage = JSONField(null=True,
                           help_text="Token usage statistics")
    depth = IntegerField(default=0,
                        help_text="Nesting depth (0=root)")
    completed_at = DateTimeField(null=True)
    
    class Meta:
        db_table = "agent_relationships"
```

### Migration SQL

```sql
CREATE TABLE agent_relationships (
    id VARCHAR(32) PRIMARY KEY,
    parent_agent_id VARCHAR(32) NOT NULL,
    child_agent_id VARCHAR(32) NOT NULL,
    relationship_type VARCHAR(32) DEFAULT 'subordinate',
    task_description TEXT,
    status VARCHAR(32) DEFAULT 'pending',
    shared_context JSON,
    result JSON,
    error_message TEXT,
    retry_count INT DEFAULT 0,
    max_retries INT DEFAULT 3,
    timeout_seconds INT DEFAULT 300,
    token_usage JSON,
    depth INT DEFAULT 0,
    create_time BIGINT,
    create_date DATETIME,
    update_time BIGINT,
    update_date DATETIME,
    completed_at DATETIME,
    INDEX idx_parent_status (parent_agent_id, status),
    INDEX idx_child_status (child_agent_id, status),
    INDEX idx_depth (depth)
);
```

## Safety & Resource Limits

### Configuration Constants

**File**: `agent/settings.py` (ADD)

```python
# Multi-Agent Configuration
MAX_SUBAGENT_DEPTH = 3          # Maximum nesting depth for subagents
MAX_SUBAGENTS_PER_AGENT = 10    # Maximum subagents a single agent can spawn
MAX_TOTAL_SUBAGENTS = 50        # Maximum total subagents in a workflow
DEFAULT_SUBAGENT_TIMEOUT = 300  # Default timeout in seconds
MAX_SUBAGENT_TIMEOUT = 1800     # Maximum allowed timeout
DEFAULT_MAX_RETRIES = 3         # Default retry attempts
MAX_TOTAL_TOKENS = 1000000      # Maximum tokens across all subagents
```

### Resource Tracker

**File**: `agent/orchestration/resource_tracker.py` (NEW)

```python
from typing import Dict, Optional
from dataclasses import dataclass, field
from datetime import datetime
import threading

@dataclass
class WorkflowResources:
    """Track resources used by a multi-agent workflow."""
    workflow_id: str
    total_subagents: int = 0
    active_subagents: int = 0
    total_tokens: int = 0
    start_time: datetime = field(default_factory=datetime.now)
    depth_counts: Dict[int, int] = field(default_factory=dict)
    
    def can_spawn(self, depth: int, max_depth: int, max_total: int) -> tuple[bool, str]:
        """Check if another subagent can be spawned."""
        if depth >= max_depth:
            return False, f"Maximum depth {max_depth} reached"
        if self.total_subagents >= max_total:
            return False, f"Maximum subagents {max_total} reached"
        return True, ""
    
    def register_spawn(self, depth: int):
        """Register a new subagent spawn."""
        self.total_subagents += 1
        self.active_subagents += 1
        self.depth_counts[depth] = self.depth_counts.get(depth, 0) + 1
    
    def register_completion(self, depth: int, tokens_used: int = 0):
        """Register subagent completion."""
        self.active_subagents = max(0, self.active_subagents - 1)
        self.total_tokens += tokens_used

class ResourceManager:
    """Manage resources across multi-agent workflows."""
    
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._workflows: Dict[str, WorkflowResources] = {}
        return cls._instance
    
    def get_or_create(self, workflow_id: str) -> WorkflowResources:
        if workflow_id not in self._workflows:
            self._workflows[workflow_id] = WorkflowResources(workflow_id=workflow_id)
        return self._workflows[workflow_id]
    
    def cleanup(self, workflow_id: str):
        self._workflows.pop(workflow_id, None)
```

## Agent Component Extension

### Agent Parameter Extension

**File**: `agent/component/agent_with_tools.py` (MODIFY)

```python
class AgentParam(LLMParam, ToolParamBase):
    """Define the Agent component parameters."""
    
    def __init__(self):
        # ... existing parameters ...
        super().__init__()
        
        # Multi-agent parameters
        self.spawn_subagents = False
        self.max_subagents = 3
        self.subagent_strategy = "parallel"  # parallel|sequential|hierarchical
        self.subagent_timeout = 300
        self.subagent_max_retries = 3
        self.aggregate_strategy = "concatenate"  # concatenate|summarize|structured
```

## Orchestration Service

### Agent Orchestrator

**File**: `agent/orchestration/orchestrator.py` (NEW)

```python
from typing import List, Dict, Optional, Any
from agent.canvas import Canvas
from api.db.db_models import AgentRelationship, DB
from api.db.services.canvas_service import UserCanvasService
from agent.orchestration.resource_tracker import ResourceManager
from agent.settings import (
    MAX_SUBAGENT_DEPTH, MAX_SUBAGENTS_PER_AGENT, MAX_TOTAL_SUBAGENTS,
    DEFAULT_SUBAGENT_TIMEOUT, DEFAULT_MAX_RETRIES
)
from common.misc_utils import get_uuid
from datetime import datetime
import asyncio
import logging

logger = logging.getLogger(__name__)


class AgentOrchestrator:
    """Orchestrates multi-agent workflows with safety controls."""
    
    @classmethod
    async def spawn_subagent(
        cls,
        parent_agent_id: str,
        parent_canvas: Canvas,
        task_description: str,
        specialized_role: Optional[str] = None,
        shared_working_memory_id: Optional[str] = None,
        depth: int = 0,
        workflow_id: Optional[str] = None
    ) -> tuple[str, AgentRelationship]:
        """
        Spawn a subordinate agent for a specific task with safety checks.
        
        Args:
            parent_agent_id: Parent agent/canvas ID
            parent_canvas: Parent Canvas instance
            task_description: Task to assign to subagent
            specialized_role: Role/purpose of subagent
            shared_working_memory_id: Working memory ID to share
            depth: Current nesting depth
            workflow_id: Workflow ID for resource tracking
        
        Returns:
            (child_agent_id, AgentRelationship)
        
        Raises:
            ValueError: If safety limits are exceeded
        """
        # Resource tracking
        workflow_id = workflow_id or parent_agent_id
        resources = ResourceManager().get_or_create(workflow_id)
        
        # Safety checks
        can_spawn, error_msg = resources.can_spawn(
            depth=depth,
            max_depth=MAX_SUBAGENT_DEPTH,
            max_total=MAX_TOTAL_SUBAGENTS
        )
        if not can_spawn:
            raise ValueError(f"Cannot spawn subagent: {error_msg}")
        
        # Create subagent DSL from parent
        parent_dsl = parent_canvas.dsl
        subagent_dsl = cls._create_subagent_dsl(
            parent_dsl=parent_dsl,
            task_description=task_description,
            specialized_role=specialized_role,
            shared_working_memory_id=shared_working_memory_id
        )
        
        # Create new canvas/agent
        subagent_id = get_uuid()
        subagent_title = f"{parent_canvas.title} - {specialized_role or 'Subagent'}"
        
        # Save subagent canvas
        UserCanvasService.save(
            id=subagent_id,
            user_id=parent_canvas._tenant_id,
            title=subagent_title,
            dsl=subagent_dsl,
            canvas_category="agent_canvas"
        )
        
        # Create relationship record
        relationship = AgentRelationship(
            id=get_uuid(),
            parent_agent_id=parent_agent_id,
            child_agent_id=subagent_id,
            relationship_type="subordinate",
            task_description=task_description,
            status="pending",
            shared_context={
                "working_memory_id": shared_working_memory_id,
                "parent_context": parent_canvas.globals,
                "specialized_role": specialized_role
            },
            depth=depth,
            max_retries=DEFAULT_MAX_RETRIES,
            timeout_seconds=DEFAULT_SUBAGENT_TIMEOUT
        )
        
        with DB.connection_context():
            relationship.save(force_insert=True)
        
        # Track resource usage
        resources.register_spawn(depth)
        
        logger.info(f"Spawned subagent {subagent_id} for parent {parent_agent_id} at depth {depth}")
        return subagent_id, relationship
    
    @classmethod
    def _create_subagent_dsl(
        cls,
        parent_dsl: dict,
        task_description: str,
        specialized_role: Optional[str],
        shared_working_memory_id: Optional[str]
    ) -> dict:
        """Create DSL for subagent based on parent and task."""
        from copy import deepcopy
        subagent_dsl = deepcopy(parent_dsl)
        
        # Modify system prompt for specialized role
        if specialized_role:
            system_prompt = f"""You are a specialized {specialized_role} agent.
Your task: {task_description}

Work collaboratively with other agents on this project. Focus on your specialized role 
and provide detailed, actionable results that can be integrated with other agents' work."""
            
            # Update the Begin component's prompt or LLM component's system prompt
            for comp_id, comp in subagent_dsl.get("components", {}).items():
                obj = comp.get("obj", {})
                if obj.get("component_name", "").lower() in ("llm", "agent"):
                    if "params" not in obj:
                        obj["params"] = {}
                    obj["params"]["system"] = system_prompt
        
        # Add shared working memory
        if shared_working_memory_id:
            memory_list = subagent_dsl.get("memory", [])
            if shared_working_memory_id not in memory_list:
                memory_list.append(shared_working_memory_id)
            subagent_dsl["memory"] = memory_list
        
        # Disable subagent spawning in child (prevent infinite recursion)
        for comp_id, comp in subagent_dsl.get("components", {}).items():
            obj = comp.get("obj", {})
            if obj.get("component_name", "").lower() == "agent":
                if "params" not in obj:
                    obj["params"] = {}
                obj["params"]["spawn_subagents"] = False
        
        # Copy project_id if parent has it
        if "project_id" in parent_dsl:
            subagent_dsl["project_id"] = parent_dsl["project_id"]
        
        return subagent_dsl
    
    @classmethod
    async def execute_subagent(
        cls,
        relationship_id: str,
        query: str,
        tenant_id: str,
        workflow_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Execute subagent with timeout and retry support.
        
        Args:
            relationship_id: AgentRelationship ID
            query: Query/task for subagent
            tenant_id: Tenant ID
            workflow_id: Workflow ID for resource tracking
        
        Returns:
            Result dictionary
        """
        with DB.connection_context():
            relationship = AgentRelationship.select().where(
                AgentRelationship.id == relationship_id
            ).first()
        
        if not relationship:
            raise ValueError(f"Relationship {relationship_id} not found")
        
        # Update status
        cls._update_relationship_status(relationship, "running")
        
        try:
            # Execute with timeout
            result = await asyncio.wait_for(
                cls._execute_subagent_internal(
                    relationship=relationship,
                    query=query,
                    tenant_id=tenant_id
                ),
                timeout=relationship.timeout_seconds
            )
            
            # Update relationship with result
            cls._update_relationship_result(relationship, result, "completed")
            
            # Track token usage if available
            if workflow_id and "token_usage" in result:
                resources = ResourceManager().get_or_create(workflow_id)
                resources.register_completion(
                    depth=relationship.depth,
                    tokens_used=result.get("token_usage", {}).get("total", 0)
                )
            
            return result
        
        except asyncio.TimeoutError:
            error_msg = f"Subagent execution timed out after {relationship.timeout_seconds}s"
            logger.error(error_msg)
            
            # Retry if possible
            if relationship.retry_count < relationship.max_retries:
                cls._update_relationship_status(
                    relationship, "pending",
                    error_msg=error_msg,
                    increment_retry=True
                )
                # Retry with exponential backoff
                await asyncio.sleep(2 ** relationship.retry_count)
                return await cls.execute_subagent(
                    relationship_id, query, tenant_id, workflow_id
                )
            
            cls._update_relationship_result(
                relationship, {"error": error_msg}, "failed"
            )
            raise
        
        except Exception as e:
            error_msg = str(e)
            logger.exception(f"Subagent execution error: {e}")
            
            # Retry if possible
            if relationship.retry_count < relationship.max_retries:
                cls._update_relationship_status(
                    relationship, "pending",
                    error_msg=error_msg,
                    increment_retry=True
                )
                await asyncio.sleep(2 ** relationship.retry_count)
                return await cls.execute_subagent(
                    relationship_id, query, tenant_id, workflow_id
                )
            
            cls._update_relationship_result(
                relationship, {"error": error_msg}, "failed"
            )
            raise
    
    @classmethod
    async def _execute_subagent_internal(
        cls,
        relationship: AgentRelationship,
        query: str,
        tenant_id: str
    ) -> Dict[str, Any]:
        """Internal execution of subagent."""
        from api.db.services.canvas_service import completion
        
        result_chunks = []
        async for chunk in completion(
            tenant_id=tenant_id,
            agent_id=relationship.child_agent_id,
            session_id=f"subagent_{relationship.id}",
            query=query
        ):
            # Parse chunk and collect results
            if isinstance(chunk, str) and chunk.startswith("data:"):
                import json
                try:
                    data = json.loads(chunk[5:])
                    if data.get("event") == "message":
                        result_chunks.append(data.get("data", {}).get("content", ""))
                except Exception:
                    pass
        
        return {
            "answer": "".join(result_chunks),
            "subagent_id": relationship.child_agent_id,
            "task": relationship.task_description
        }
    
    @classmethod
    def _update_relationship_status(
        cls,
        relationship: AgentRelationship,
        status: str,
        error_msg: Optional[str] = None,
        increment_retry: bool = False
    ):
        """Update relationship status."""
        with DB.connection_context():
            updates = {"status": status}
            if error_msg:
                updates["error_message"] = error_msg
            if increment_retry:
                updates["retry_count"] = relationship.retry_count + 1
            
            AgentRelationship.update(**updates).where(
                AgentRelationship.id == relationship.id
            ).execute()
    
    @classmethod
    def _update_relationship_result(
        cls,
        relationship: AgentRelationship,
        result: Dict,
        status: str
    ):
        """Update relationship with result."""
        with DB.connection_context():
            AgentRelationship.update(
                result=result,
                status=status,
                completed_at=datetime.now() if status in ("completed", "failed") else None
            ).where(AgentRelationship.id == relationship.id).execute()
    
    @classmethod
    async def coordinate_agents(
        cls,
        parent_agent_id: str,
        queries: List[Dict[str, str]],
        tenant_id: str,
        strategy: str = "parallel",
        depth: int = 0,
        workflow_id: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Coordinate multiple subagents with specified strategy.
        
        Args:
            parent_agent_id: Parent agent ID
            queries: List of {task_description, query, specialized_role}
            tenant_id: Tenant ID
            strategy: "parallel"|"sequential"|"hierarchical"
            depth: Current depth level
            workflow_id: Workflow ID for resource tracking
        
        Returns:
            List of results from subagents
        """
        workflow_id = workflow_id or parent_agent_id
        
        # Validate number of subagents
        if len(queries) > MAX_SUBAGENTS_PER_AGENT:
            queries = queries[:MAX_SUBAGENTS_PER_AGENT]
            logger.warning(f"Truncated subagent list to {MAX_SUBAGENTS_PER_AGENT}")
        
        # Get parent canvas
        e, parent_canvas_data = UserCanvasService.get_by_canvas_id(parent_agent_id)
        if not e or not parent_canvas_data:
            raise ValueError(f"Parent agent {parent_agent_id} not found")
        
        # Reconstruct Canvas object
        import json
        parent_canvas = Canvas(
            dsl=json.dumps(parent_canvas_data["dsl"]),
            tenant_id=tenant_id,
            canvas_id=parent_agent_id
        )
        parent_canvas.title = parent_canvas_data.get("title", "Agent")
        
        # Get shared working memory if project exists
        shared_working_memory_id = None
        project_id = parent_canvas_data.get("dsl", {}).get("project_id")
        if project_id:
            from memory.services.working_memory import WorkingMemoryService
            working_memory = WorkingMemoryService.get_project_working_memory(
                project_id, tenant_id
            )
            if working_memory:
                shared_working_memory_id = working_memory.id
        
        # Spawn subagents
        relationships = []
        for query_info in queries:
            try:
                subagent_id, relationship = await cls.spawn_subagent(
                    parent_agent_id=parent_agent_id,
                    parent_canvas=parent_canvas,
                    task_description=query_info.get("task_description", ""),
                    specialized_role=query_info.get("specialized_role"),
                    shared_working_memory_id=shared_working_memory_id,
                    depth=depth + 1,
                    workflow_id=workflow_id
                )
                relationships.append((relationship, query_info.get("query", "")))
            except ValueError as e:
                logger.warning(f"Could not spawn subagent: {e}")
                break
        
        # Execute based on strategy
        if strategy == "parallel":
            results = await cls._execute_parallel(
                relationships, tenant_id, workflow_id
            )
        elif strategy == "sequential":
            results = await cls._execute_sequential(
                relationships, tenant_id, workflow_id
            )
        elif strategy == "hierarchical":
            results = await cls._execute_hierarchical(
                relationships, tenant_id, workflow_id, depth
            )
        else:
            raise ValueError(f"Unknown strategy: {strategy}")
        
        return results
    
    @classmethod
    async def _execute_parallel(
        cls,
        relationships: List[tuple],
        tenant_id: str,
        workflow_id: str
    ) -> List[Dict[str, Any]]:
        """Execute all subagents in parallel."""
        tasks = [
            cls.execute_subagent(rel.id, query, tenant_id, workflow_id)
            for rel, query in relationships
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Convert exceptions to error results
        processed = []
        for r in results:
            if isinstance(r, Exception):
                processed.append({"error": str(r)})
            else:
                processed.append(r)
        return processed
    
    @classmethod
    async def _execute_sequential(
        cls,
        relationships: List[tuple],
        tenant_id: str,
        workflow_id: str
    ) -> List[Dict[str, Any]]:
        """Execute subagents sequentially, passing context forward."""
        results = []
        accumulated_context = ""
        
        for rel, query in relationships:
            # Enrich query with accumulated context
            enriched_query = query
            if accumulated_context:
                enriched_query = f"""Previous results:
{accumulated_context}

Your task:
{query}"""
            
            try:
                result = await cls.execute_subagent(
                    rel.id, enriched_query, tenant_id, workflow_id
                )
                results.append(result)
                # Add to accumulated context
                accumulated_context += f"\n\n[{rel.task_description}]:\n{result.get('answer', '')}"
            except Exception as e:
                results.append({"error": str(e)})
        
        return results
    
    @classmethod
    async def _execute_hierarchical(
        cls,
        relationships: List[tuple],
        tenant_id: str,
        workflow_id: str,
        current_depth: int
    ) -> List[Dict[str, Any]]:
        """
        Execute in hierarchical manner - first level parallel,
        then aggregate and spawn coordinator if needed.
        """
        # First, execute all at current level in parallel
        parallel_results = await cls._execute_parallel(
            relationships, tenant_id, workflow_id
        )
        
        # If we have many results and haven't reached max depth,
        # spawn a coordinator to synthesize
        if len(parallel_results) > 3 and current_depth < MAX_SUBAGENT_DEPTH - 1:
            # Create synthesis task
            synthesis_content = "\n\n".join([
                f"[Result {i+1}]: {r.get('answer', str(r))}"
                for i, r in enumerate(parallel_results)
            ])
            
            # Get parent canvas for coordinator
            if relationships:
                parent_id = relationships[0][0].parent_agent_id
                e, parent_data = UserCanvasService.get_by_canvas_id(parent_id)
                if e and parent_data:
                    import json
                    parent_canvas = Canvas(
                        dsl=json.dumps(parent_data["dsl"]),
                        tenant_id=tenant_id,
                        canvas_id=parent_id
                    )
                    parent_canvas.title = parent_data.get("title", "Agent")
                    
                    # Spawn coordinator
                    coord_id, coord_rel = await cls.spawn_subagent(
                        parent_agent_id=parent_id,
                        parent_canvas=parent_canvas,
                        task_description="Synthesize and coordinate results",
                        specialized_role="coordinator",
                        depth=current_depth + 1,
                        workflow_id=workflow_id
                    )
                    
                    coord_query = f"""You are a coordinator agent. Synthesize these results into a coherent response:

{synthesis_content}

Provide a unified, well-structured summary that integrates all the information."""
                    
                    coord_result = await cls.execute_subagent(
                        coord_rel.id, coord_query, tenant_id, workflow_id
                    )
                    return [coord_result]
        
        return parallel_results
    
    @classmethod
    def aggregate_results(
        cls,
        results: List[Dict[str, Any]],
        aggregation_strategy: str = "concatenate"
    ) -> str:
        """
        Aggregate results from multiple subagents.
        
        Args:
            results: List of result dictionaries
            aggregation_strategy: "concatenate"|"summarize"|"structured"
        
        Returns:
            Aggregated result string
        """
        if not results:
            return ""
        
        # Filter out error results
        valid_results = [r for r in results if "error" not in r]
        error_results = [r for r in results if "error" in r]
        
        if aggregation_strategy == "concatenate":
            parts = []
            for i, r in enumerate(valid_results):
                task = r.get("task", f"Task {i+1}")
                answer = r.get("answer", str(r))
                parts.append(f"## {task}\n\n{answer}")
            
            aggregated = "\n\n---\n\n".join(parts)
            
            if error_results:
                error_summary = "\n".join([
                    f"- Error: {r.get('error', 'Unknown error')}"
                    for r in error_results
                ])
                aggregated += f"\n\n---\n\n## Errors\n\n{error_summary}"
            
            return aggregated
        
        elif aggregation_strategy == "structured":
            import json
            return json.dumps({
                "results": valid_results,
                "errors": error_results,
                "total": len(results),
                "successful": len(valid_results)
            }, ensure_ascii=False, indent=2)
        
        else:  # Default to concatenate
            return cls.aggregate_results(results, "concatenate")
    
    @classmethod
    def cleanup_workflow(cls, workflow_id: str):
        """Clean up resources after workflow completion."""
        ResourceManager().cleanup(workflow_id)
        logger.info(f"Cleaned up workflow {workflow_id}")
    
    @classmethod
    def get_workflow_status(cls, parent_agent_id: str) -> Dict[str, Any]:
        """Get status of all subagents for a parent agent."""
        with DB.connection_context():
            relationships = list(AgentRelationship.select().where(
                AgentRelationship.parent_agent_id == parent_agent_id
            ).dicts())
        
        status_counts = {}
        for rel in relationships:
            status = rel.get("status", "unknown")
            status_counts[status] = status_counts.get(status, 0) + 1
        
        return {
            "parent_agent_id": parent_agent_id,
            "total_subagents": len(relationships),
            "status_counts": status_counts,
            "relationships": relationships
        }
```

## API Endpoints

### Multi-Agent Endpoints

**File**: `api/apps/sdk/agents.py` (MODIFY)

```python
@manager.route('/agents/<agent_id>/spawn', methods=['POST'])
@token_required
async def spawn_subagent(tenant_id, agent_id):
    """Spawn a subordinate agent."""
    req = await get_request_json()
    
    from agent.orchestration.orchestrator import AgentOrchestrator
    from api.db.services.canvas_service import UserCanvasService
    import json
    
    # Get parent canvas
    e, canvas_data = UserCanvasService.get_by_canvas_id(agent_id)
    if not e:
        return get_error_data_result("Agent not found")
    
    # Create Canvas object
    canvas = Canvas(
        dsl=json.dumps(canvas_data["dsl"]),
        tenant_id=tenant_id,
        canvas_id=agent_id
    )
    canvas.title = canvas_data.get("title", "Agent")
    
    try:
        # Spawn subagent
        subagent_id, relationship = await AgentOrchestrator.spawn_subagent(
            parent_agent_id=agent_id,
            parent_canvas=canvas,
            task_description=req.get("task_description", ""),
            specialized_role=req.get("specialized_role"),
            shared_working_memory_id=req.get("working_memory_id"),
            depth=req.get("depth", 0)
        )
        
        return get_json_result(data={
            "subagent_id": subagent_id,
            "relationship_id": relationship.id
        })
    except ValueError as e:
        return get_error_data_result(str(e))

@manager.route('/agents/<agent_id>/coordinate', methods=['POST'])
@token_required
async def coordinate_agents(tenant_id, agent_id):
    """Coordinate multiple subagents for a task."""
    req = await get_request_json()
    
    from agent.orchestration.orchestrator import AgentOrchestrator
    
    queries = req.get("queries", [])
    strategy = req.get("strategy", "parallel")
    
    if not queries:
        return get_error_data_result("No queries provided")
    
    try:
        results = await AgentOrchestrator.coordinate_agents(
            parent_agent_id=agent_id,
            queries=queries,
            tenant_id=tenant_id,
            strategy=strategy
        )
        
        aggregated = AgentOrchestrator.aggregate_results(
            results,
            req.get("aggregate_strategy", "concatenate")
        )
        
        return get_json_result(data={
            "results": results,
            "aggregated": aggregated
        })
    except Exception as e:
        return get_error_data_result(str(e))

@manager.route('/agents/<agent_id>/relationships', methods=['GET'])
@token_required
async def get_agent_relationships(tenant_id, agent_id):
    """Get agent relationships (parent/child)."""
    from agent.orchestration.orchestrator import AgentOrchestrator
    
    status = AgentOrchestrator.get_workflow_status(agent_id)
    return get_json_result(data=status)

@manager.route('/agents/<agent_id>/subagents/<relationship_id>/cancel', methods=['POST'])
@token_required
async def cancel_subagent(tenant_id, agent_id, relationship_id):
    """Cancel a running subagent."""
    from api.db.db_models import AgentRelationship, DB
    
    with DB.connection_context():
        rel = AgentRelationship.select().where(
            AgentRelationship.id == relationship_id,
            AgentRelationship.parent_agent_id == agent_id
        ).first()
        
        if not rel:
            return get_error_data_result("Relationship not found")
        
        AgentRelationship.update(
            status="cancelled"
        ).where(AgentRelationship.id == relationship_id).execute()
    
    return get_json_result(data={"status": "cancelled"})
```

## Configuration

### Agent DSL Extension

Agents can enable multi-agent in their DSL:

```json
{
  "components": {
    "agent_1": {
      "obj": {
        "component_name": "Agent",
        "params": {
          "spawn_subagents": true,
          "max_subagents": 5,
          "subagent_strategy": "parallel",
          "subagent_timeout": 300,
          "aggregate_strategy": "concatenate"
        }
      }
    }
  }
}
```

## Integration with Working Memory

When subagents share working memory:

1. All subagents can read the shared working memory
2. Write operations use distributed locking (already implemented in WorkingMemoryService)
3. Each subagent's contributions are tagged with their agent_id
4. Query operations can filter by agent_id if needed

```python
# Save to shared working memory from subagent
await WorkingMemoryService.save_to_working_memory(
    project_id=project_id,
    tenant_id=tenant_id,
    message_dict={
        "user_id": user_id,
        "agent_id": subagent_id,  # Track which agent contributed
        "session_id": session_id,
        "user_input": query,
        "agent_response": response
    }
)

# Query with agent filter
results = WorkingMemoryService.query_working_memory(
    project_id=project_id,
    tenant_id=tenant_id,
    query="relevant context",
    agent_ids=["subagent_1", "subagent_2"]  # Filter by specific agents
)
```

## Error Handling & Recovery

### Error Types

1. **Transient Errors**: Network timeouts, connection issues → Retry with backoff
2. **Resource Errors**: Token limits, depth limits → Return partial results
3. **Fatal Errors**: Invalid configuration, access denied → Fail immediately

### Recovery Strategies

```python
class RecoveryStrategy(Enum):
    RETRY = "retry"           # Retry with exponential backoff
    SKIP = "skip"             # Skip failed subagent, continue others
    FAIL_FAST = "fail_fast"   # Fail entire workflow on first error
    FALLBACK = "fallback"     # Use parent agent as fallback
```

## Testing Strategy

### Unit Tests

**File**: `test/testcases/test_orchestration/test_orchestrator.py` (NEW)

```python
import pytest
from unittest.mock import Mock, patch, AsyncMock
from agent.orchestration.orchestrator import AgentOrchestrator
from agent.orchestration.resource_tracker import ResourceManager, WorkflowResources

class TestResourceTracker:
    def test_can_spawn_within_limits(self):
        resources = WorkflowResources(workflow_id="test")
        can_spawn, msg = resources.can_spawn(depth=1, max_depth=3, max_total=10)
        assert can_spawn
        assert msg == ""
    
    def test_cannot_spawn_max_depth(self):
        resources = WorkflowResources(workflow_id="test")
        can_spawn, msg = resources.can_spawn(depth=3, max_depth=3, max_total=10)
        assert not can_spawn
        assert "depth" in msg.lower()
    
    def test_cannot_spawn_max_total(self):
        resources = WorkflowResources(workflow_id="test")
        resources.total_subagents = 10
        can_spawn, msg = resources.can_spawn(depth=1, max_depth=3, max_total=10)
        assert not can_spawn
        assert "subagents" in msg.lower()

class TestAgentOrchestrator:
    @pytest.mark.asyncio
    async def test_spawn_subagent_success(self):
        """Test successful subagent spawning."""
        # Setup mocks
        with patch('agent.orchestration.orchestrator.UserCanvasService') as mock_service:
            mock_service.save = Mock()
            # Test implementation
            pass
    
    @pytest.mark.asyncio
    async def test_spawn_subagent_depth_limit(self):
        """Test depth limit enforcement."""
        pass
    
    @pytest.mark.asyncio
    async def test_coordinate_parallel(self):
        """Test parallel execution strategy."""
        pass
    
    @pytest.mark.asyncio
    async def test_coordinate_sequential(self):
        """Test sequential execution with context passing."""
        pass
    
    def test_aggregate_concatenate(self):
        """Test result aggregation with concatenate strategy."""
        results = [
            {"answer": "Result 1", "task": "Task 1"},
            {"answer": "Result 2", "task": "Task 2"}
        ]
        aggregated = AgentOrchestrator.aggregate_results(results, "concatenate")
        assert "Result 1" in aggregated
        assert "Result 2" in aggregated
    
    def test_aggregate_with_errors(self):
        """Test aggregation handles errors gracefully."""
        results = [
            {"answer": "Result 1", "task": "Task 1"},
            {"error": "Failed to execute"}
        ]
        aggregated = AgentOrchestrator.aggregate_results(results, "concatenate")
        assert "Result 1" in aggregated
        assert "Error" in aggregated
```

## Implementation Checklist

- [ ] Add AgentRelationship model to db_models.py
- [ ] Create agent/settings.py with configuration constants
- [ ] Create agent/orchestration/__init__.py
- [ ] Create agent/orchestration/resource_tracker.py
- [ ] Create agent/orchestration/orchestrator.py
- [ ] Extend AgentParam in agent_with_tools.py
- [ ] Add API endpoints in api/apps/sdk/agents.py
- [ ] Create test files
- [ ] Run database migration
- [ ] Integration testing with working memory

## Next Steps

1. Review enhanced design
2. Implement database schema changes
3. Implement resource tracker
4. Implement orchestrator service
5. Extend Agent component
6. Add API endpoints
7. Write comprehensive tests
8. Integration testing with working memory
