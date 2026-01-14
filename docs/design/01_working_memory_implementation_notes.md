# Working Memory Implementation Notes

## Database Migration Approach

### Migration Method

RAGFlow uses a **declarative migration approach** in `api/db/db_models.py`:

1. **Model Definition**: Fields are added to the model class (e.g., `Memory` model)
2. **Migration Function**: `migrate_db()` function adds columns using `alter_db_add_column()`
3. **Error Handling**: `alter_db_add_column()` gracefully handles:
   - Duplicate column errors (column already exists)
   - Operational errors
   - Other exceptions

### Implementation

```python
# In Memory model
project_id = CharField(max_length=32, null=True, index=True, ...)
is_working_memory = BooleanField(default=False, index=True, ...)

# In migrate_db() function
alter_db_add_column(migrator, "memory", "project_id", CharField(...))
alter_db_add_column(migrator, "memory", "is_working_memory", BooleanField(...))
```

### Why This Approach?

- **Idempotent**: Can run multiple times safely
- **Backward Compatible**: New fields are nullable, existing data unaffected
- **Automatic**: Runs on server startup via `init_database_tables()`
- **Error Resilient**: Handles duplicate column errors gracefully

## Testing Strategy

### Test Structure

RAGFlow uses **pytest** with a structured approach:

1. **Test Organization**:
   - `test/unit_test/` - Unit tests for services/utilities
   - `test/testcases/test_web_api/` - Integration tests for API endpoints
   - `test/testcases/test_http_api/` - HTTP API tests
   - `test/testcases/test_sdk_api/` - SDK API tests

2. **Test Patterns**:
   - **Fixtures**: `conftest.py` files for shared fixtures
   - **Parametrize**: `@pytest.mark.parametrize` for multiple test cases
   - **Markers**: `@pytest.mark.p1`, `p2`, `p3` for test priority
   - **Authorization Tests**: Separate test classes for auth validation
   - **Helper Functions**: `common.py` for reusable API call functions

### Working Memory Tests Created

#### 1. Service Integration Tests (`test/testcases/test_web_api/test_memory_app/test_working_memory_service.py`)

**Note:** These are integration tests (not unit tests) as they require the full database and service stack.

Tests the `WorkingMemoryService` class directly:
- `test_create_project_working_memory()` - Create working memory
- `test_get_project_working_memory()` - Retrieve working memory
- `test_get_nonexistent_working_memory()` - Handle missing memory
- `test_tenant_isolation()` - Verify tenant isolation
- `test_query_empty_working_memory()` - Query empty memory
- `test_save_to_working_memory_nonexistent()` - Error handling

**Requirements:**
- Database connection (MySQL/PostgreSQL)
- Redis connection
- Full RAGFlow environment
- `ZHIPU_AI_API_KEY` environment variable

#### 2. API Integration Tests (`test/testcases/test_web_api/test_memory_app/test_working_memory.py`)

Tests API endpoints:
- **Authorization Tests**: Invalid auth scenarios
- **Create Tests**: Create working memory with validation
- **Get Tests**: Retrieve working memory
- **Query Tests**: Query working memory content
- **Message Management Tests**: List, update, delete messages
- **Tenant Isolation Tests**: Verify security

### Helper Functions Added

In `test/testcases/test_web_api/common.py`:
- `create_working_memory()` - Create working memory
- `get_working_memory()` - Get working memory
- `query_working_memory()` - Query working memory
- `list_working_memory_messages()` - List messages
- `update_working_memory_message()` - Update message
- `delete_working_memory_message()` - Delete message
- `add_manual_working_memory_entry()` - Add manual entry

### Running Tests

**Prerequisites:**
- Set `OPENROUTER_API_KEY` or `ZHIPU_AI_API_KEY` environment variable
- Database and Redis must be running
- Full RAGFlow environment setup

```bash
# Option 1: Use OpenRouter (recommended, free model available)
export OPENROUTER_API_KEY="your_openrouter_api_key_here"

# Option 2: Use ZHIPU-AI (legacy)
export ZHIPU_AI_API_KEY="your_zhipu_api_key_here"

# Run all working memory API tests
uv run pytest test/testcases/test_web_api/test_memory_app/test_working_memory.py -v

# Run service integration tests (requires full environment)
uv run pytest test/testcases/test_web_api/test_memory_app/test_working_memory_service.py -v

# Run with specific markers
uv run pytest -m p1 test/testcases/test_web_api/test_memory_app/test_working_memory.py

# Skip service tests if environment not fully set up
SKIP_SERVICE_TESTS=true uv run pytest test/testcases/test_web_api/test_memory_app/test_working_memory_service.py -v
```

**Note:** Service tests are integration tests (not unit tests) as they require:
- Database connection
- Redis connection
- Full service stack initialization

**Model Configuration:**
- If `OPENROUTER_API_KEY` is set, tests use `xiaomi/mimo-v2-flash:free@OpenRouter` (free model)
- If only `ZHIPU_AI_API_KEY` is set, tests use `glm-4-flash@ZHIPU-AI`
- OpenRouter is preferred when both are available

## Test Coverage

### Critical Paths Tested

1. ✅ **Database Migration**: Fields added correctly
2. ✅ **Service Layer**: All WorkingMemoryService methods
3. ✅ **API Endpoints**: All working memory endpoints
4. ✅ **Authorization**: Auth validation
5. ✅ **Tenant Isolation**: Security verification
6. ✅ **Error Handling**: Missing memory, invalid inputs
7. ✅ **Message Operations**: CRUD operations on messages

### Test Priorities

- **P1**: Critical functionality (create, get, basic operations)
- **P2**: Edge cases, validation, error handling
- **P3**: Advanced features, performance, integration

## Migration Verification

### How to Verify Migration

1. **Check Database Schema**:
   ```sql
   DESCRIBE memory;
   -- Should show project_id and is_working_memory columns
   ```

2. **Check Indexes**:
   ```sql
   SHOW INDEXES FROM memory;
   -- Should show indexes on project_id and is_working_memory
   ```

3. **Run Tests**:
   ```bash
   uv run pytest test/unit_test/memory/test_working_memory_service.py::TestWorkingMemoryService::test_create_project_working_memory -v
   ```

## Next Steps for Testing

1. **Integration with Canvas**: Test Canvas loading working memory
2. **Multi-Agent Scenarios**: Test multiple agents sharing working memory
3. **Concurrency Tests**: Test Redis locking with concurrent writes
4. **Performance Tests**: Test query performance with large datasets
5. **End-to-End Tests**: Test complete flow from agent execution to working memory

