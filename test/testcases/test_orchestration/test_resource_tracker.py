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
"""Unit tests for resource tracker."""

import pytest
from datetime import datetime, timedelta

from agent.orchestration.resource_tracker import WorkflowResources, ResourceManager


class TestWorkflowResources:
    """Tests for WorkflowResources class."""
    
    def test_init(self):
        """Test WorkflowResources initialization."""
        resources = WorkflowResources(workflow_id="test-workflow")
        
        assert resources.workflow_id == "test-workflow"
        assert resources.total_subagents == 0
        assert resources.active_subagents == 0
        assert resources.total_tokens == 0
        assert resources.errors == 0
        assert isinstance(resources.start_time, datetime)
        assert resources.depth_counts == {}
    
    def test_can_spawn_within_limits(self):
        """Test spawning is allowed within resource limits."""
        resources = WorkflowResources(workflow_id="test")
        
        can_spawn, msg = resources.can_spawn(depth=1, max_depth=3, max_total=10)
        
        assert can_spawn is True
        assert msg == ""
    
    def test_can_spawn_at_depth_zero(self):
        """Test spawning at root depth."""
        resources = WorkflowResources(workflow_id="test")
        
        can_spawn, msg = resources.can_spawn(depth=0, max_depth=3, max_total=10)
        
        assert can_spawn is True
    
    def test_cannot_spawn_at_max_depth(self):
        """Test spawning is blocked at maximum depth."""
        resources = WorkflowResources(workflow_id="test")
        
        can_spawn, msg = resources.can_spawn(depth=3, max_depth=3, max_total=10)
        
        assert can_spawn is False
        assert "depth" in msg.lower()
        assert "3" in msg
    
    def test_cannot_spawn_exceeding_max_depth(self):
        """Test spawning is blocked when exceeding maximum depth."""
        resources = WorkflowResources(workflow_id="test")
        
        can_spawn, msg = resources.can_spawn(depth=5, max_depth=3, max_total=10)
        
        assert can_spawn is False
        assert "depth" in msg.lower()
    
    def test_cannot_spawn_at_max_total(self):
        """Test spawning is blocked when maximum total subagents reached."""
        resources = WorkflowResources(workflow_id="test")
        resources.total_subagents = 10
        
        can_spawn, msg = resources.can_spawn(depth=1, max_depth=3, max_total=10)
        
        assert can_spawn is False
        assert "subagents" in msg.lower()
    
    def test_cannot_spawn_exceeding_max_total(self):
        """Test spawning is blocked when exceeding maximum total."""
        resources = WorkflowResources(workflow_id="test")
        resources.total_subagents = 15
        
        can_spawn, msg = resources.can_spawn(depth=1, max_depth=3, max_total=10)
        
        assert can_spawn is False
    
    def test_register_spawn(self):
        """Test registering a subagent spawn."""
        resources = WorkflowResources(workflow_id="test")
        
        resources.register_spawn(depth=1)
        
        assert resources.total_subagents == 1
        assert resources.active_subagents == 1
        assert resources.depth_counts == {1: 1}
        
        # Spawn another at same depth
        resources.register_spawn(depth=1)
        
        assert resources.total_subagents == 2
        assert resources.active_subagents == 2
        assert resources.depth_counts == {1: 2}
        
        # Spawn at different depth
        resources.register_spawn(depth=2)
        
        assert resources.total_subagents == 3
        assert resources.active_subagents == 3
        assert resources.depth_counts == {1: 2, 2: 1}
    
    def test_register_completion(self):
        """Test registering subagent completion."""
        resources = WorkflowResources(workflow_id="test")
        resources.total_subagents = 3
        resources.active_subagents = 3
        
        resources.register_completion(depth=1, tokens_used=100)
        
        assert resources.active_subagents == 2
        assert resources.total_tokens == 100
        
        resources.register_completion(depth=1, tokens_used=50)
        
        assert resources.active_subagents == 1
        assert resources.total_tokens == 150
    
    def test_register_completion_no_negative_active(self):
        """Test that active_subagents doesn't go negative."""
        resources = WorkflowResources(workflow_id="test")
        resources.active_subagents = 0
        
        resources.register_completion(depth=1)
        
        assert resources.active_subagents == 0
    
    def test_register_error(self):
        """Test registering an error."""
        resources = WorkflowResources(workflow_id="test")
        
        resources.register_error()
        assert resources.errors == 1
        
        resources.register_error()
        assert resources.errors == 2
    
    def test_get_stats(self):
        """Test getting resource statistics."""
        resources = WorkflowResources(workflow_id="test-123")
        resources.total_subagents = 5
        resources.active_subagents = 2
        resources.total_tokens = 1000
        resources.errors = 1
        resources.depth_counts = {0: 1, 1: 3, 2: 1}
        
        stats = resources.get_stats()
        
        assert stats["workflow_id"] == "test-123"
        assert stats["total_subagents"] == 5
        assert stats["active_subagents"] == 2
        assert stats["total_tokens"] == 1000
        assert stats["errors"] == 1
        assert stats["depth_distribution"] == {0: 1, 1: 3, 2: 1}
        assert "duration_seconds" in stats
        assert stats["duration_seconds"] >= 0


class TestResourceManager:
    """Tests for ResourceManager singleton."""
    
    def test_singleton(self):
        """Test ResourceManager is a singleton."""
        manager1 = ResourceManager()
        manager2 = ResourceManager()
        
        assert manager1 is manager2
    
    def test_get_or_create_new(self):
        """Test creating new workflow resources."""
        manager = ResourceManager()
        workflow_id = f"test-{datetime.now().timestamp()}"
        
        resources = manager.get_or_create(workflow_id)
        
        assert resources is not None
        assert resources.workflow_id == workflow_id
        
        # Cleanup
        manager.cleanup(workflow_id)
    
    def test_get_or_create_existing(self):
        """Test getting existing workflow resources."""
        manager = ResourceManager()
        workflow_id = f"test-{datetime.now().timestamp()}"
        
        resources1 = manager.get_or_create(workflow_id)
        resources1.total_subagents = 5
        
        resources2 = manager.get_or_create(workflow_id)
        
        assert resources2 is resources1
        assert resources2.total_subagents == 5
        
        # Cleanup
        manager.cleanup(workflow_id)
    
    def test_get_nonexistent(self):
        """Test getting non-existent workflow returns None."""
        manager = ResourceManager()
        
        resources = manager.get("nonexistent-workflow-12345")
        
        assert resources is None
    
    def test_cleanup(self):
        """Test cleanup returns stats and removes workflow."""
        manager = ResourceManager()
        workflow_id = f"test-cleanup-{datetime.now().timestamp()}"
        
        resources = manager.get_or_create(workflow_id)
        resources.total_subagents = 3
        resources.total_tokens = 500
        
        stats = manager.cleanup(workflow_id)
        
        assert stats is not None
        assert stats["total_subagents"] == 3
        assert stats["total_tokens"] == 500
        
        # Verify workflow is removed
        assert manager.get(workflow_id) is None
    
    def test_cleanup_nonexistent(self):
        """Test cleanup of non-existent workflow returns None."""
        manager = ResourceManager()
        
        stats = manager.cleanup("nonexistent-workflow-xyz")
        
        assert stats is None
    
    def test_get_all_stats(self):
        """Test getting stats for all workflows."""
        manager = ResourceManager()
        wf1 = f"test-stats-1-{datetime.now().timestamp()}"
        wf2 = f"test-stats-2-{datetime.now().timestamp()}"
        
        manager.get_or_create(wf1).total_subagents = 2
        manager.get_or_create(wf2).total_subagents = 5
        
        all_stats = manager.get_all_stats()
        
        assert wf1 in all_stats
        assert wf2 in all_stats
        assert all_stats[wf1]["total_subagents"] == 2
        assert all_stats[wf2]["total_subagents"] == 5
        
        # Cleanup
        manager.cleanup(wf1)
        manager.cleanup(wf2)


class TestResourceLimitsIntegration:
    """Integration tests for resource limits."""
    
    def test_spawn_limit_workflow(self):
        """Test spawning respects workflow limits."""
        resources = WorkflowResources(workflow_id="limit-test")
        max_depth = 3
        max_total = 5
        
        # Should allow spawning up to max_total
        for i in range(5):
            can_spawn, _ = resources.can_spawn(depth=1, max_depth=max_depth, max_total=max_total)
            assert can_spawn is True
            resources.register_spawn(depth=1)
        
        # 6th spawn should fail
        can_spawn, msg = resources.can_spawn(depth=1, max_depth=max_depth, max_total=max_total)
        assert can_spawn is False
        assert "5" in msg  # max_total mentioned in error
    
    def test_depth_limit_workflow(self):
        """Test depth limits are enforced."""
        resources = WorkflowResources(workflow_id="depth-test")
        max_depth = 3
        max_total = 100
        
        # Depth 0, 1, 2 should work
        for depth in range(3):
            can_spawn, _ = resources.can_spawn(depth=depth, max_depth=max_depth, max_total=max_total)
            assert can_spawn is True
        
        # Depth 3 should fail
        can_spawn, msg = resources.can_spawn(depth=3, max_depth=max_depth, max_total=max_total)
        assert can_spawn is False

