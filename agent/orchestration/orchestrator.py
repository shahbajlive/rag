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
"""
Multi-Agent Orchestration Service.

Provides capabilities for spawning, coordinating, and managing multiple agents
working together on complex tasks with safety controls and resource management.
"""
from typing import List, Dict, Optional, Any
from copy import deepcopy
from datetime import datetime
import asyncio
import json
import logging

from agent.canvas import Canvas
from agent.orchestration.resource_tracker import ResourceManager
from agent.settings import (
    MAX_SUBAGENT_DEPTH,
    MAX_SUBAGENTS_PER_AGENT,
    MAX_TOTAL_SUBAGENTS,
    DEFAULT_SUBAGENT_TIMEOUT,
    DEFAULT_MAX_RETRIES,
)
from api.db.db_models import AgentRelationship, DB
from api.db.services.canvas_service import UserCanvasService
from common.misc_utils import get_uuid

logger = logging.getLogger(__name__)


class AgentOrchestrator:
    """
    Orchestrates multi-agent workflows with safety controls.
    
    Provides:
    - Subagent spawning with depth and resource limits
    - Multiple execution strategies (parallel, sequential, hierarchical)
    - Result aggregation
    - Error handling with retries
    - Resource tracking across workflows
    """
    
    @classmethod
    async def spawn_subagent(
        cls,
        parent_agent_id: str,
        parent_canvas: Canvas,
        task_description: str,
        specialized_role: Optional[str] = None,
        shared_working_memory_id: Optional[str] = None,
        depth: int = 0,
        workflow_id: Optional[str] = None,
        timeout_seconds: Optional[int] = None,
        max_retries: Optional[int] = None
    ) -> tuple[str, AgentRelationship]:
        """
        Spawn a subordinate agent for a specific task with safety checks.
        
        Args:
            parent_agent_id: Parent agent/canvas ID
            parent_canvas: Parent Canvas instance
            task_description: Task to assign to subagent
            specialized_role: Role/purpose of subagent (e.g., "researcher", "analyst")
            shared_working_memory_id: Working memory ID to share between agents
            depth: Current nesting depth
            workflow_id: Workflow ID for resource tracking
            timeout_seconds: Execution timeout (default: DEFAULT_SUBAGENT_TIMEOUT)
            max_retries: Maximum retry attempts (default: DEFAULT_MAX_RETRIES)
        
        Returns:
            Tuple of (child_agent_id, AgentRelationship)
        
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
            logger.warning(f"Cannot spawn subagent: {error_msg}")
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
        subagent_title = f"{getattr(parent_canvas, 'title', 'Agent')} - {specialized_role or 'Subagent'}"
        
        # Save subagent canvas
        with DB.connection_context():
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
            max_retries=max_retries or DEFAULT_MAX_RETRIES,
            timeout_seconds=timeout_seconds or DEFAULT_SUBAGENT_TIMEOUT
        )
        
        with DB.connection_context():
            relationship.save(force_insert=True)
        
        # Track resource usage
        resources.register_spawn(depth)
        
        logger.info(
            f"Spawned subagent {subagent_id} (role: {specialized_role}) "
            f"for parent {parent_agent_id} at depth {depth}"
        )
        return subagent_id, relationship
    
    @classmethod
    def _create_subagent_dsl(
        cls,
        parent_dsl: dict,
        task_description: str,
        specialized_role: Optional[str],
        shared_working_memory_id: Optional[str]
    ) -> dict:
        """
        Create DSL for subagent based on parent and task.
        
        Args:
            parent_dsl: Parent agent's DSL configuration
            task_description: Task assigned to subagent
            specialized_role: Specialized role for the subagent
            shared_working_memory_id: ID of shared working memory
        
        Returns:
            Modified DSL dictionary for the subagent
        """
        subagent_dsl = deepcopy(parent_dsl)
        
        # Create specialized system prompt
        if specialized_role:
            system_prompt = f"""You are a specialized {specialized_role} agent.

Your assigned task: {task_description}

Guidelines:
- Focus exclusively on your specialized role
- Provide detailed, actionable results
- Work collaboratively - your output will be combined with other agents
- Be thorough but concise in your responses
- If you need information from other agents, clearly state what you need"""
            
            # Update the components' system prompt
            for comp_id, comp in subagent_dsl.get("components", {}).items():
                obj = comp.get("obj", {})
                comp_name = obj.get("component_name", "").lower()
                
                if comp_name in ("llm", "agent"):
                    if "params" not in obj:
                        obj["params"] = {}
                    obj["params"]["system"] = system_prompt
                    
                    # Disable subagent spawning to prevent infinite recursion
                    obj["params"]["spawn_subagents"] = False
        
        # Add shared working memory if provided
        if shared_working_memory_id:
            memory_list = subagent_dsl.get("memory", [])
            if shared_working_memory_id not in memory_list:
                memory_list.append(shared_working_memory_id)
            subagent_dsl["memory"] = memory_list
        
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
            tenant_id: Tenant ID for access control
            workflow_id: Workflow ID for resource tracking
        
        Returns:
            Result dictionary with answer and metadata
        
        Raises:
            ValueError: If relationship not found
            asyncio.TimeoutError: If execution times out
        """
        with DB.connection_context():
            relationship = AgentRelationship.select().where(
                AgentRelationship.id == relationship_id
            ).first()
        
        if not relationship:
            raise ValueError(f"Relationship {relationship_id} not found")
        
        # Update status to running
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
            
            # Track completion
            if workflow_id:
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
                # Exponential backoff
                await asyncio.sleep(2 ** relationship.retry_count)
                return await cls.execute_subagent(
                    relationship_id, query, tenant_id, workflow_id
                )
            
            cls._update_relationship_result(
                relationship, {"error": error_msg}, "failed"
            )
            
            if workflow_id:
                ResourceManager().get_or_create(workflow_id).register_error()
            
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
            
            if workflow_id:
                ResourceManager().get_or_create(workflow_id).register_error()
            
            raise
    
    @classmethod
    async def _execute_subagent_internal(
        cls,
        relationship: AgentRelationship,
        query: str,
        tenant_id: str
    ) -> Dict[str, Any]:
        """
        Internal execution of subagent via canvas completion.
        
        Args:
            relationship: AgentRelationship record
            query: Query to execute
            tenant_id: Tenant ID
        
        Returns:
            Result dictionary with answer and metadata
        """
        from api.db.services.canvas_service import completion
        
        result_chunks = []
        async for chunk in completion(
            tenant_id=tenant_id,
            agent_id=relationship.child_agent_id,
            session_id=f"subagent_{relationship.id}",
            query=query
        ):
            # Parse streaming chunks
            if isinstance(chunk, str) and chunk.startswith("data:"):
                try:
                    data = json.loads(chunk[5:])
                    if data.get("event") == "message":
                        content = data.get("data", {}).get("content", "")
                        result_chunks.append(content)
                except json.JSONDecodeError:
                    pass
        
        return {
            "answer": "".join(result_chunks),
            "subagent_id": relationship.child_agent_id,
            "task": relationship.task_description,
            "role": relationship.shared_context.get("specialized_role") if relationship.shared_context else None
        }
    
    @classmethod
    def _update_relationship_status(
        cls,
        relationship: AgentRelationship,
        status: str,
        error_msg: Optional[str] = None,
        increment_retry: bool = False
    ):
        """Update relationship status in database."""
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
        """Update relationship with execution result."""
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
        Coordinate multiple subagents with specified execution strategy.
        
        Args:
            parent_agent_id: Parent agent ID
            queries: List of task configurations:
                - task_description: Description of the task
                - query: The actual query/prompt
                - specialized_role: Optional role for the subagent
            tenant_id: Tenant ID for access control
            strategy: Execution strategy
                - "parallel": Execute all subagents simultaneously
                - "sequential": Execute one after another, passing context
                - "hierarchical": Parallel execution with coordinator synthesis
            depth: Current nesting depth
            workflow_id: Workflow ID for resource tracking
        
        Returns:
            List of results from all subagents
        
        Raises:
            ValueError: If parent agent not found or invalid strategy
        """
        workflow_id = workflow_id or parent_agent_id
        
        # Validate number of subagents
        if len(queries) > MAX_SUBAGENTS_PER_AGENT:
            queries = queries[:MAX_SUBAGENTS_PER_AGENT]
            logger.warning(f"Truncated subagent list to {MAX_SUBAGENTS_PER_AGENT}")
        
        # Get parent canvas
        with DB.connection_context():
            e, parent_canvas_data = UserCanvasService.get_by_canvas_id(parent_agent_id)
        
        if not e or not parent_canvas_data:
            raise ValueError(f"Parent agent {parent_agent_id} not found")
        
        # Reconstruct Canvas object
        dsl = parent_canvas_data.get("dsl", {})
        if not isinstance(dsl, str):
            dsl = json.dumps(dsl)
        
        parent_canvas = Canvas(
            dsl=dsl,
            tenant_id=tenant_id,
            canvas_id=parent_agent_id
        )
        parent_canvas.title = parent_canvas_data.get("title", "Agent")
        
        # Get shared working memory if project exists
        shared_working_memory_id = None
        project_id = parent_canvas_data.get("dsl", {}).get("project_id")
        if project_id:
            try:
                from memory.services.working_memory import WorkingMemoryService
                working_memory = WorkingMemoryService.get_project_working_memory(
                    project_id, tenant_id
                )
                if working_memory:
                    shared_working_memory_id = working_memory.id
            except Exception as e:
                logger.warning(f"Could not get working memory: {e}")
        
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
        
        if not relationships:
            logger.warning("No subagents could be spawned")
            return []
        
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
                relationships, tenant_id, workflow_id, depth, parent_canvas
            )
        else:
            raise ValueError(f"Unknown execution strategy: {strategy}")
        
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
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                processed.append({
                    "error": str(r),
                    "task": relationships[i][0].task_description
                })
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
            # Enrich query with accumulated context from previous agents
            enriched_query = query
            if accumulated_context:
                enriched_query = f"""Previous agents have produced the following results:

{accumulated_context}

Based on this context, please complete your task:
{query}"""
            
            try:
                result = await cls.execute_subagent(
                    rel.id, enriched_query, tenant_id, workflow_id
                )
                results.append(result)
                
                # Add to accumulated context for next agent
                role = result.get("role", "Agent")
                answer = result.get("answer", "")
                accumulated_context += f"\n\n[{role} - {rel.task_description}]:\n{answer}"
                
            except Exception as e:
                results.append({
                    "error": str(e),
                    "task": rel.task_description
                })
        
        return results
    
    @classmethod
    async def _execute_hierarchical(
        cls,
        relationships: List[tuple],
        tenant_id: str,
        workflow_id: str,
        current_depth: int,
        parent_canvas: Canvas
    ) -> List[Dict[str, Any]]:
        """
        Execute in hierarchical manner.
        
        First executes all subagents in parallel, then spawns a coordinator
        to synthesize results if there are many and depth allows.
        """
        # First, execute all at current level in parallel
        parallel_results = await cls._execute_parallel(
            relationships, tenant_id, workflow_id
        )
        
        # Get valid results
        valid_results = [r for r in parallel_results if "error" not in r]
        
        # Spawn coordinator if needed and allowed
        if len(valid_results) > 3 and current_depth < MAX_SUBAGENT_DEPTH - 1:
            # Build synthesis content from all results
            synthesis_parts = []
            for i, r in enumerate(parallel_results):
                role = r.get("role", f"Agent {i+1}")
                task = r.get("task", "Task")
                answer = r.get("answer", r.get("error", "No result"))
                synthesis_parts.append(f"[{role} - {task}]:\n{answer}")
            
            synthesis_content = "\n\n---\n\n".join(synthesis_parts)
            
            try:
                # Spawn coordinator agent
                coord_id, coord_rel = await cls.spawn_subagent(
                    parent_agent_id=relationships[0][0].parent_agent_id,
                    parent_canvas=parent_canvas,
                    task_description="Synthesize and coordinate results from multiple agents",
                    specialized_role="coordinator",
                    depth=current_depth + 1,
                    workflow_id=workflow_id
                )
                
                coord_query = f"""You are a coordinator agent responsible for synthesizing results from multiple specialized agents.

The following results have been produced:

{synthesis_content}

Your task:
1. Analyze all results for consistency and completeness
2. Identify any gaps or contradictions
3. Synthesize the information into a coherent, unified response
4. Ensure the final output addresses the original task comprehensively

Provide a well-structured synthesis that integrates all the valuable information."""
                
                coord_result = await cls.execute_subagent(
                    coord_rel.id, coord_query, tenant_id, workflow_id
                )
                
                # Return coordinator result along with original results
                return parallel_results + [coord_result]
                
            except Exception as e:
                logger.warning(f"Could not spawn coordinator: {e}")
        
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
            results: List of result dictionaries from subagents
            aggregation_strategy: How to combine results
                - "concatenate": Join all results with separators
                - "structured": Return as JSON structure
        
        Returns:
            Aggregated result string
        """
        if not results:
            return ""
        
        # Separate valid and error results
        valid_results = [r for r in results if "error" not in r]
        error_results = [r for r in results if "error" in r]
        
        if aggregation_strategy == "concatenate":
            parts = []
            for r in valid_results:
                role = r.get("role", "Agent")
                task = r.get("task", "Task")
                answer = r.get("answer", str(r))
                parts.append(f"## {role}: {task}\n\n{answer}")
            
            aggregated = "\n\n---\n\n".join(parts)
            
            if error_results:
                error_summary = "\n".join([
                    f"- {r.get('task', 'Task')}: {r.get('error', 'Unknown error')}"
                    for r in error_results
                ])
                aggregated += f"\n\n---\n\n## Errors\n\n{error_summary}"
            
            return aggregated
        
        elif aggregation_strategy == "structured":
            return json.dumps({
                "results": valid_results,
                "errors": error_results,
                "total": len(results),
                "successful": len(valid_results),
                "failed": len(error_results)
            }, ensure_ascii=False, indent=2)
        
        else:
            # Default to concatenate
            return cls.aggregate_results(results, "concatenate")
    
    @classmethod
    def cleanup_workflow(cls, workflow_id: str) -> Optional[Dict]:
        """
        Clean up resources after workflow completion.
        
        Args:
            workflow_id: Workflow identifier
        
        Returns:
            Final workflow statistics or None
        """
        stats = ResourceManager().cleanup(workflow_id)
        logger.info(f"Cleaned up workflow {workflow_id}")
        return stats
    
    @classmethod
    def get_workflow_status(cls, parent_agent_id: str) -> Dict[str, Any]:
        """
        Get status of all subagents for a parent agent.
        
        Args:
            parent_agent_id: Parent agent ID
        
        Returns:
            Status information including all relationships
        """
        with DB.connection_context():
            # Get relationships where this agent is parent
            as_parent = list(AgentRelationship.select().where(
                AgentRelationship.parent_agent_id == parent_agent_id
            ).dicts())
            
            # Get relationships where this agent is child
            as_child = list(AgentRelationship.select().where(
                AgentRelationship.child_agent_id == parent_agent_id
            ).dicts())
        
        # Count by status
        status_counts = {}
        for rel in as_parent:
            status = rel.get("status", "unknown")
            status_counts[status] = status_counts.get(status, 0) + 1
        
        # Get resource stats if available
        resource_stats = None
        resources = ResourceManager().get(parent_agent_id)
        if resources:
            resource_stats = resources.get_stats()
        
        return {
            "agent_id": parent_agent_id,
            "as_parent": {
                "total_children": len(as_parent),
                "status_counts": status_counts,
                "relationships": as_parent
            },
            "as_child": {
                "parents": [r.get("parent_agent_id") for r in as_child],
                "relationships": as_child
            },
            "resource_stats": resource_stats
        }
    
    @classmethod
    def cancel_subagent(cls, relationship_id: str) -> bool:
        """
        Cancel a running subagent.
        
        Args:
            relationship_id: Relationship ID to cancel
        
        Returns:
            True if cancelled successfully
        """
        with DB.connection_context():
            updated = AgentRelationship.update(
                status="cancelled",
                completed_at=datetime.now()
            ).where(
                AgentRelationship.id == relationship_id,
                AgentRelationship.status.in_(["pending", "running"])
            ).execute()
        
        if updated:
            logger.info(f"Cancelled subagent relationship {relationship_id}")
            return True
        return False
    
    @classmethod
    def cancel_workflow(cls, parent_agent_id: str) -> int:
        """
        Cancel all subagents in a workflow.
        
        Args:
            parent_agent_id: Parent agent ID
        
        Returns:
            Number of relationships cancelled
        """
        with DB.connection_context():
            updated = AgentRelationship.update(
                status="cancelled",
                completed_at=datetime.now()
            ).where(
                AgentRelationship.parent_agent_id == parent_agent_id,
                AgentRelationship.status.in_(["pending", "running"])
            ).execute()
        
        if updated:
            logger.info(f"Cancelled {updated} subagents for parent {parent_agent_id}")
        
        # Cleanup resources
        cls.cleanup_workflow(parent_agent_id)
        
        return updated

