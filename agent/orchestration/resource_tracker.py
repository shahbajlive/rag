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
Resource tracking for multi-agent workflows.

Provides resource management and safety controls to prevent runaway agent spawning.
"""
from typing import Dict, Optional
from dataclasses import dataclass, field
from datetime import datetime
import threading
import logging

logger = logging.getLogger(__name__)


@dataclass
class WorkflowResources:
    """Track resources used by a multi-agent workflow."""
    workflow_id: str
    total_subagents: int = 0
    active_subagents: int = 0
    total_tokens: int = 0
    start_time: datetime = field(default_factory=datetime.now)
    depth_counts: Dict[int, int] = field(default_factory=dict)
    errors: int = 0
    
    def can_spawn(self, depth: int, max_depth: int, max_total: int) -> tuple[bool, str]:
        """
        Check if another subagent can be spawned.
        
        Args:
            depth: Current nesting depth
            max_depth: Maximum allowed depth
            max_total: Maximum total subagents allowed
        
        Returns:
            Tuple of (can_spawn: bool, error_message: str)
        """
        if depth >= max_depth:
            return False, f"Maximum nesting depth {max_depth} reached (current: {depth})"
        if self.total_subagents >= max_total:
            return False, f"Maximum total subagents {max_total} reached"
        return True, ""
    
    def register_spawn(self, depth: int):
        """
        Register a new subagent spawn.
        
        Args:
            depth: Nesting depth of the new subagent
        """
        self.total_subagents += 1
        self.active_subagents += 1
        self.depth_counts[depth] = self.depth_counts.get(depth, 0) + 1
        logger.debug(
            f"Workflow {self.workflow_id}: spawned subagent at depth {depth}, "
            f"total={self.total_subagents}, active={self.active_subagents}"
        )
    
    def register_completion(self, depth: int, tokens_used: int = 0):
        """
        Register subagent completion.
        
        Args:
            depth: Nesting depth of completed subagent
            tokens_used: Number of tokens used by the subagent
        """
        self.active_subagents = max(0, self.active_subagents - 1)
        self.total_tokens += tokens_used
        logger.debug(
            f"Workflow {self.workflow_id}: completed subagent at depth {depth}, "
            f"active={self.active_subagents}, total_tokens={self.total_tokens}"
        )
    
    def register_error(self):
        """Register an error occurrence."""
        self.errors += 1
    
    def get_stats(self) -> Dict:
        """Get current resource statistics."""
        return {
            "workflow_id": self.workflow_id,
            "total_subagents": self.total_subagents,
            "active_subagents": self.active_subagents,
            "total_tokens": self.total_tokens,
            "errors": self.errors,
            "depth_distribution": dict(self.depth_counts),
            "duration_seconds": (datetime.now() - self.start_time).total_seconds()
        }


class ResourceManager:
    """
    Singleton manager for tracking resources across multi-agent workflows.
    
    Thread-safe implementation using double-checked locking pattern.
    """
    
    _instance: Optional["ResourceManager"] = None
    _lock = threading.Lock()
    
    def __new__(cls) -> "ResourceManager":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._workflows: Dict[str, WorkflowResources] = {}
                    instance._workflow_lock = threading.Lock()
                    cls._instance = instance
        return cls._instance
    
    def get_or_create(self, workflow_id: str) -> WorkflowResources:
        """
        Get existing workflow resources or create new ones.
        
        Args:
            workflow_id: Unique workflow identifier
        
        Returns:
            WorkflowResources instance for the workflow
        """
        with self._workflow_lock:
            if workflow_id not in self._workflows:
                self._workflows[workflow_id] = WorkflowResources(workflow_id=workflow_id)
                logger.info(f"Created resource tracker for workflow {workflow_id}")
            return self._workflows[workflow_id]
    
    def get(self, workflow_id: str) -> Optional[WorkflowResources]:
        """
        Get workflow resources without creating.
        
        Args:
            workflow_id: Unique workflow identifier
        
        Returns:
            WorkflowResources if exists, None otherwise
        """
        with self._workflow_lock:
            return self._workflows.get(workflow_id)
    
    def cleanup(self, workflow_id: str) -> Optional[Dict]:
        """
        Clean up workflow resources and return final stats.
        
        Args:
            workflow_id: Workflow identifier to cleanup
        
        Returns:
            Final resource statistics or None if workflow not found
        """
        with self._workflow_lock:
            resources = self._workflows.pop(workflow_id, None)
            if resources:
                stats = resources.get_stats()
                logger.info(f"Cleaned up workflow {workflow_id}: {stats}")
                return stats
            return None
    
    def get_all_stats(self) -> Dict[str, Dict]:
        """
        Get statistics for all active workflows.
        
        Returns:
            Dictionary mapping workflow_id to stats
        """
        with self._workflow_lock:
            return {
                wf_id: resources.get_stats()
                for wf_id, resources in self._workflows.items()
            }
    
    def cleanup_stale(self, max_age_seconds: int = 3600):
        """
        Clean up workflows that have been running too long.
        
        Args:
            max_age_seconds: Maximum age in seconds before cleanup
        """
        now = datetime.now()
        stale_ids = []
        
        with self._workflow_lock:
            for wf_id, resources in self._workflows.items():
                age = (now - resources.start_time).total_seconds()
                if age > max_age_seconds:
                    stale_ids.append(wf_id)
        
        for wf_id in stale_ids:
            self.cleanup(wf_id)
            logger.warning(f"Cleaned up stale workflow {wf_id}")

