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
from typing import Optional, List, Dict
import logging

from api.db.services.memory_service import MemoryService
from api.db.joint_services.memory_message_service import save_to_memory, query_message
from memory.services.messages import MessageService
from common.misc_utils import get_uuid
from common.time_utils import current_timestamp

logger = logging.getLogger(__name__)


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
        memory_type: List[str] = None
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
        if memory_type is None:
            memory_type = ["raw", "semantic"]
        
        # Use existing MemoryService to create memory
        # Set is_working_memory=True and project_id
        memory_name = f"{name} (Working Memory)"
        
        obj, memory = MemoryService.create_memory(
            tenant_id=tenant_id,
            name=memory_name,
            memory_type=memory_type,
            embd_id=embd_id,
            llm_id=llm_id
        )
        
        if not obj:
            return False, memory
        
        # Update with working memory flags
        update_dict = {
            "project_id": project_id,
            "is_working_memory": True
        }
        
        MemoryService.update_memory(
            tenant_id=tenant_id,
            memory_id=memory.id,
            update_dict=update_dict
        )
        
        # Refresh memory object to get updated fields
        memory = MemoryService.get_by_memory_id(memory.id)
        
        # Create working memory index
        try:
            cls._create_working_memory_index(memory, project_id, embd_id)
        except Exception as e:
            logger.error(f"Failed to create working memory index: {e}")
            # #region agent log
            try:
                import time
                import json
                log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:91","message":"Index creation failed, verifying if index exists","data":{"project_id":project_id,"memory_id":memory.id,"error":str(e),"error_type":type(e).__name__},"sessionId":"debug-session","runId":"run1","hypothesisId":"I"}) + "\n"
                with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                    f.write(log_data)
                    f.flush()
            except Exception as log_err:
                logger.error(f"Debug log write failed: {log_err}")
            # #endregion
            
            # FIX: Verify if index actually exists before returning success
            # Wrap has_index check in try-except in case connection also fails
            try:
                index_exists = MessageService.has_index(project_id, memory.id)
                if not index_exists:
                    # #region agent log
                    try:
                        import time
                        import json
                        log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:100","message":"Index does NOT exist - propagating error","data":{"project_id":project_id,"memory_id":memory.id},"sessionId":"debug-session","runId":"run1","hypothesisId":"I"}) + "\n"
                        with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                            f.write(log_data)
                            f.flush()
                    except Exception as log_err:
                        logger.error(f"Debug log write failed: {log_err}")
                    # #endregion
                    return False, f"Failed to create working memory index: {e}"
                else:
                    # #region agent log
                    try:
                        import time
                        import json
                        log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:108","message":"Index exists despite error - continuing","data":{"project_id":project_id,"memory_id":memory.id},"sessionId":"debug-session","runId":"run1","hypothesisId":"I"}) + "\n"
                        with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                            f.write(log_data)
                            f.flush()
                    except Exception as log_err:
                        logger.error(f"Debug log write failed: {log_err}")
                    # #endregion
                    logger.info(f"Index already exists for project {project_id}, continuing...")
            except Exception as check_err:
                # If has_index check also fails (e.g., connection error), propagate original error
                logger.error(f"Failed to verify index existence: {check_err}")
                return False, f"Failed to create working memory index: {e}"
        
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
        # get_by_filter returns model objects, not dicts
        if memories:
            # Refresh to get all fields including project_id and is_working_memory
            memory = MemoryService.get_by_memory_id(memories[0].id)
            return memory
        return None
    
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
        from rag.utils.redis_conn import RedisDistributedLock
        
        # Acquire distributed lock for write operations
        lock_key = f"working_memory_lock:{project_id}"
        lock = RedisDistributedLock(lock_key, timeout=5, blocking_timeout=2)
        
        try:
            if not lock.acquire():
                return False, "Could not acquire lock for working memory write"
            
            memory = cls.get_project_working_memory(project_id, tenant_id)
            if not memory:
                # Lazy initialization: create working memory if it doesn't exist
                # This requires additional parameters, so we return error for now
                # In practice, working memory should be created before first use
                return False, f"Working memory not found for project {project_id}"
            
            return await save_to_memory(memory.id, message_dict)
        except Exception as e:
            logger.error(f"Error saving to working memory: {e}")
            return False, str(e)
        finally:
            try:
                lock.release()
            except Exception:
                pass
    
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
        
        # query_message expects memory_id as a list
        filter_dict = {
            "memory_id": [memory.id],
        }
        # Add agent_id filter if provided
        if agent_ids:
            filter_dict["agent_id"] = agent_ids
        
        # query_message expects specific params format
        params = {
            "query": query,
            "top_n": top_k,  # query_message uses top_n, not top_k
            "similarity_threshold": 0.0,  # Default threshold
            "keywords_similarity_weight": 0.7  # Default weight
        }
        
        try:
            return query_message(filter_dict, params)
        except Exception as e:
            logger.error(f"Error querying working memory: {e}")
            return []
    
    @classmethod
    def _create_working_memory_index(cls, memory, project_id: str, embd_id: str):
        """Create vector index for working memory.
        
        Args:
            memory: Memory object (already created)
            project_id: Project identifier
            embd_id: Embedding model ID
        """
        # #region agent log
        try:
            import time
            import json
            log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:222","message":"Starting working memory index creation","data":{"project_id":project_id,"memory_id":memory.id if memory else None,"embd_id":embd_id},"sessionId":"debug-session","runId":"run1","hypothesisId":"A"}) + "\n"
            with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                f.write(log_data)
                f.flush()
        except Exception as e:
            logger.error(f"Debug log write failed: {e}")
        # #endregion
        from api.db.services.llm_service import LLMBundle
        
        # Get embedding model to determine vector size
        # FIX: Use memory.tenant_id instead of None
        # #region agent log
        try:
            import time
            import json
            log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:283","message":"Creating LLMBundle","data":{"tenant_id":str(memory.tenant_id),"embd_id":embd_id,"memory_id":memory.id if memory else None},"sessionId":"debug-session","runId":"run1","hypothesisId":"K"}) + "\n"
            with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                f.write(log_data)
                f.flush()
        except Exception as e:
            logger.error(f"Debug log write failed: {e}")
        # #endregion
        from common.constants import LLMType
        llm_bundle = LLMBundle(tenant_id=memory.tenant_id, llm_type=LLMType.EMBEDDING, llm_name=embd_id)
        # #region agent log
        try:
            import time
            import json
            log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:295","message":"Got LLMBundle, encoding sample to get vector_size","data":{"embd_id":embd_id},"sessionId":"debug-session","runId":"run1","hypothesisId":"E"}) + "\n"
            with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                f.write(log_data)
                f.flush()
        except Exception as e:
            logger.error(f"Debug log write failed: {e}")
        # #endregion
        
        # Get vector size by encoding a sample text (same pattern as memory_message_service.py)
        try:
            sample_embeddings, _ = llm_bundle.encode(["test"])
            vector_size = len(sample_embeddings[0])
            # #region agent log
            try:
                import time
                import json
                log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:308","message":"Got vector_size from sample encoding","data":{"embd_id":embd_id,"vector_size":vector_size},"sessionId":"debug-session","runId":"run1","hypothesisId":"E"}) + "\n"
                with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                    f.write(log_data)
                    f.flush()
            except Exception as e:
                logger.error(f"Debug log write failed: {e}")
            # #endregion
        except Exception as e:
            # #region agent log
            try:
                import time
                import json
                log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:320","message":"Embedding encode failed","data":{"embd_id":embd_id,"error":str(e),"error_type":type(e).__name__},"sessionId":"debug-session","runId":"run1","hypothesisId":"E"}) + "\n"
                with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                    f.write(log_data)
                    f.flush()
            except Exception as log_e:
                logger.error(f"Debug log write failed: {log_e}")
            # #endregion
            raise Exception(f"Embedding model {embd_id} encode failed: {e}")
        
        # uid = project_id (creates index: memory_{project_id})
        # memory_id = memory.id (the Memory table record ID, used in document IDs)
        # Retry logic for transient connection issues
        max_retries = 5
        last_error = None
        for attempt in range(max_retries):
            try:
                # #region agent log
                if attempt > 0:
                    try:
                        import time
                        import json
                        log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:350","message":"Retrying MessageService.create_index","data":{"project_id":project_id,"memory_id":memory.id,"attempt":attempt+1,"max_retries":max_retries},"sessionId":"debug-session","runId":"run1","hypothesisId":"B"}) + "\n"
                        with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                            f.write(log_data)
                            f.flush()
                    except Exception as e:
                        logger.error(f"Debug log write failed: {e}")
                    # Refresh connection pool on retry to get fresh connections
                    # Use the configured backend (currently only Elasticsearch and Infinity are supported for msgStoreConn)
                    try:
                        from common import settings
                        doc_engine = settings.DOC_ENGINE.lower()
                        
                        if doc_engine == "infinity":
                            from common.doc_store.infinity_conn_pool import INFINITY_CONN
                            INFINITY_CONN.refresh_conn_pool()
                            logger.info(f"Refreshed Infinity connection pool before retry {attempt + 1}")
                        elif doc_engine == "elasticsearch":
                            from common.doc_store.es_conn_pool import ES_CONN
                            ES_CONN.refresh_conn()
                            logger.info(f"Refreshed Elasticsearch connection before retry {attempt + 1}")
                        # Note: OpenSearch and OceanBase are not yet configured for msgStoreConn in settings.py
                        # When they are added, connection refresh logic should be added here
                    except Exception as refresh_err:
                        logger.warning(f"Failed to refresh connection pool for {doc_engine}: {refresh_err}")
                # #endregion
                MessageService.create_index(
                    uid=project_id,  # Creates index: memory_{project_id}
                    memory_id=memory.id,  # Memory table ID (e.g., "mem_abc123")
                    vector_size=vector_size
                )
                # #region agent log
                try:
                    import time
                    import json
                    log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:262","message":"MessageService.create_index succeeded","data":{"project_id":project_id,"memory_id":memory.id,"attempt":attempt+1},"sessionId":"debug-session","runId":"run1","hypothesisId":"B"}) + "\n"
                    with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                        f.write(log_data)
                        f.flush()
                except Exception as e:
                    logger.error(f"Debug log write failed: {e}")
                # #endregion
                return  # Success, exit retry loop
            except Exception as e:
                last_error = e
                error_str = str(e)
                error_type_name = type(e).__name__
                # Check if it's a transient connection error that we should retry
                # TSocket errors can appear as "TSocket read 0 bytes" in the message
                # or as TTransportException in the exception type
                is_transient_error = (
                    "TSocket read 0 bytes" in error_str or
                    "TSocket" in error_type_name or
                    "TTransportException" in error_type_name or
                    "TTransport" in error_type_name or
                    ("connection" in error_str.lower() and ("lost" in error_str.lower() or "closed" in error_str.lower() or "reset" in error_str.lower())) or
                    "timeout" in error_str.lower()
                )
                
                # #region agent log
                try:
                    import time
                    import json
                    log_data = json.dumps({"id":f"log_{int(time.time()*1000)}","timestamp":int(time.time()*1000),"location":"working_memory.py:272","message":"MessageService.create_index failed","data":{"project_id":project_id,"memory_id":memory.id,"error":error_str,"error_type":type(e).__name__,"attempt":attempt+1,"is_transient":is_transient_error,"will_retry":is_transient_error and attempt < max_retries - 1},"sessionId":"debug-session","runId":"run1","hypothesisId":"B,C"}) + "\n"
                    with open('/Users/shahbajhussan/PycharmProjects/Personal/rag/.cursor/debug.log', 'a') as f:
                        f.write(log_data)
                        f.flush()
                except Exception as e2:
                    logger.error(f"Debug log write failed: {e2}")
                # #endregion
                
                # Only retry on transient errors and if we have retries left
                if is_transient_error and attempt < max_retries - 1:
                    import time as time_module
                    # Exponential backoff with longer initial delay: 1s, 2s, 3s, 4s
                    delay = 1.0 * (attempt + 1)
                    time_module.sleep(delay)
                    continue
                else:
                    # Not a transient error or out of retries, raise the exception
                    raise
        
        # If we exhausted all retries, raise the last error
        if last_error:
            raise last_error
    
    @classmethod
    def archive_working_memory(cls, project_id: str, tenant_id: str) -> tuple[bool, str]:
        """
        Archive working memory to long-term memory.
        Compresses and moves working memory content to regular memory.
        
        Args:
            project_id: Project identifier
            tenant_id: Tenant ID for access control
        
        Returns:
            (success: bool, message: str)
        """
        # TODO: Implement compression and archival logic
        # 1. Retrieve all working memory messages
        # 2. Summarize/compress using LLM
        # 3. Create long-term memory entry
        # 4. Delete working memory index
        return False, "Archive functionality not yet implemented"