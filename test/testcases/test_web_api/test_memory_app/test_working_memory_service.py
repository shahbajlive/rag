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
Integration tests for WorkingMemoryService.

Note: These tests require:
- Database connection (MySQL/PostgreSQL)
- Redis connection
- Full RAGFlow environment setup
- ZHIPU_AI_API_KEY environment variable

These are integration tests, not unit tests, as they test the full service stack.
"""
import os
import uuid
import pytest


def get_uuid():
    """Generate a UUID hex string."""
    return uuid.uuid1().hex

# Skip all tests if required environment is not available
pytestmark = pytest.mark.skipif(
    os.getenv("ZHIPU_AI_API_KEY") is None and os.getenv("OPENROUTER_API_KEY") is None,
    reason="ZHIPU_AI_API_KEY or OPENROUTER_API_KEY environment variable must be set for integration tests"
)


def get_default_llm_id():
    """Get default LLM ID based on available API keys."""
    if os.getenv("OPENROUTER_API_KEY"):
        return "xiaomi/mimo-v2-flash:free@OpenRouter"
    return "glm-4-flash@ZHIPU-AI"


def get_default_embd_id():
    """Get default embedding model ID based on available API keys."""
    if os.getenv("OPENROUTER_API_KEY"):
        return "thenlper/gte-base@OpenRouter"
    return "BAAI/bge-small-en-v1.5@Builtin"


@pytest.mark.skipif(
    os.getenv("SKIP_SERVICE_TESTS", "false").lower() == "true",
    reason="Service tests require full database and Redis setup"
)
class TestWorkingMemoryService:
    """Integration tests for WorkingMemoryService."""
    
    @pytest.mark.p1
    def test_create_project_working_memory(self):
        """Test creating working memory for a project."""
        try:
            from memory.services.working_memory import WorkingMemoryService
        except ImportError as e:
            pytest.skip(f"WorkingMemoryService not available: {e}")
        
        project_id = get_uuid()
        tenant_id = get_uuid()
        name = "Test Project"
        embd_id = get_default_embd_id()
        llm_id = get_default_llm_id()
        
        success, result = WorkingMemoryService.create_project_working_memory(
            project_id=project_id,
            tenant_id=tenant_id,
            name=name,
            embd_id=embd_id,
            llm_id=llm_id,
            memory_type=["raw", "semantic"]
        )
        
        assert success is True, result
        assert result is not None, "Memory object should be returned"
        assert result.project_id == project_id, "Project ID should match"
        assert result.is_working_memory is True, "Should be marked as working memory"
        assert result.tenant_id == tenant_id, "Tenant ID should match"
        
        # Cleanup
        try:
            from api.db.services.memory_service import MemoryService
            MemoryService.delete_memory(result.id)
        except Exception:
            pass  # Cleanup failure is acceptable in tests
    
    @pytest.mark.p1
    def test_get_project_working_memory(self):
        """Test retrieving working memory for a project."""
        try:
            from memory.services.working_memory import WorkingMemoryService
            from api.db.services.memory_service import MemoryService
        except ImportError as e:
            pytest.skip(f"Required services not available: {e}")
        
        project_id = get_uuid()
        tenant_id = get_uuid()
        
        # Create working memory
        success, memory = WorkingMemoryService.create_project_working_memory(
            project_id=project_id,
            tenant_id=tenant_id,
            name="Test Project",
            embd_id=get_default_embd_id(),
            llm_id=get_default_llm_id()
        )
        assert success is True, memory
        
        # Retrieve it
        retrieved = WorkingMemoryService.get_project_working_memory(project_id, tenant_id)
        assert retrieved is not None, "Should retrieve working memory"
        assert retrieved.id == memory.id, "Should be the same memory"
        assert retrieved.project_id == project_id, "Project ID should match"
        
        # Cleanup
        try:
            MemoryService.delete_memory(memory.id)
        except Exception:
            pass
    
    @pytest.mark.p2
    def test_get_nonexistent_working_memory(self):
        """Test retrieving non-existent working memory."""
        try:
            from memory.services.working_memory import WorkingMemoryService
        except ImportError as e:
            pytest.skip(f"WorkingMemoryService not available: {e}")
        
        project_id = get_uuid()
        tenant_id = get_uuid()
        
        retrieved = WorkingMemoryService.get_project_working_memory(project_id, tenant_id)
        assert retrieved is None, "Should return None for non-existent working memory"
    
    @pytest.mark.p2
    def test_tenant_isolation(self):
        """Test that working memory is tenant-isolated."""
        try:
            from memory.services.working_memory import WorkingMemoryService
            from api.db.services.memory_service import MemoryService
        except ImportError as e:
            pytest.skip(f"Required services not available: {e}")
        
        project_id = get_uuid()
        tenant_id_1 = get_uuid()
        tenant_id_2 = get_uuid()
        
        # Create working memory for tenant 1
        success, memory = WorkingMemoryService.create_project_working_memory(
            project_id=project_id,
            tenant_id=tenant_id_1,
            name="Test Project",
            embd_id=get_default_embd_id(),
            llm_id=get_default_llm_id()
        )
        assert success is True, memory
        
        # Try to retrieve with tenant 2 (should not find it)
        retrieved = WorkingMemoryService.get_project_working_memory(project_id, tenant_id_2)
        assert retrieved is None, "Should not retrieve working memory from different tenant"
        
        # Should retrieve with tenant 1
        retrieved = WorkingMemoryService.get_project_working_memory(project_id, tenant_id_1)
        assert retrieved is not None, "Should retrieve with correct tenant"
        
        # Cleanup
        try:
            MemoryService.delete_memory(memory.id)
        except Exception:
            pass
    
    @pytest.mark.p2
    def test_query_empty_working_memory(self):
        """Test querying empty working memory."""
        try:
            from memory.services.working_memory import WorkingMemoryService
            from api.db.services.memory_service import MemoryService
        except ImportError as e:
            pytest.skip(f"Required services not available: {e}")
        
        project_id = get_uuid()
        tenant_id = get_uuid()
        
        # Create working memory
        success, memory = WorkingMemoryService.create_project_working_memory(
            project_id=project_id,
            tenant_id=tenant_id,
            name="Test Project",
            embd_id=get_default_embd_id(),
            llm_id=get_default_llm_id()
        )
        assert success is True, memory
        
        # Query empty working memory
        results = WorkingMemoryService.query_working_memory(
            project_id=project_id,
            tenant_id=tenant_id,
            query="test query",
            top_k=5
        )
        assert isinstance(results, list), "Should return a list"
        assert len(results) == 0, "Should return empty list for empty working memory"
        
        # Cleanup
        try:
            MemoryService.delete_memory(memory.id)
        except Exception:
            pass
    
    @pytest.mark.p3
    def test_save_to_working_memory_nonexistent(self):
        """Test saving to non-existent working memory."""
        try:
            import asyncio
            from memory.services.working_memory import WorkingMemoryService
        except ImportError as e:
            pytest.skip(f"Required services not available: {e}")
        
        project_id = get_uuid()
        tenant_id = get_uuid()
        
        message_dict = {
            "user_id": tenant_id,
            "agent_id": get_uuid(),
            "session_id": get_uuid(),
            "user_input": "Test input",
            "agent_response": "Test response"
        }
        
        success, message = asyncio.run(
            WorkingMemoryService.save_to_working_memory(
                project_id=project_id,
                tenant_id=tenant_id,
                message_dict=message_dict
            )
        )
        assert success is False, "Should fail for non-existent working memory"
        assert "not found" in message.lower(), "Error message should indicate not found"

