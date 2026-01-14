#!/usr/bin/env python3
"""
Test script to investigate Infinity connection issues during create_table.
This script will:
1. Test basic connection to Infinity
2. Try to create a simple table
3. Try to delete the table
4. Report any errors with full details
"""

import sys
import os
import traceback
import time

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def test_infinity_connection():
    """Test Infinity connection and table operations."""
    print("=" * 80)
    print("Testing Infinity Connection")
    print("=" * 80)
    
    try:
        # Set environment variable before importing settings
        if "DOC_ENGINE" not in os.environ:
            os.environ["DOC_ENGINE"] = "infinity"
        
        from common import settings
        import infinity
        from infinity.common import ConflictType
        from infinity.index import IndexInfo, IndexType
        
        print("\n1. Initializing settings...")
        settings.init_settings()
        
        # Ensure Infinity config is set
        if not hasattr(settings, 'INFINITY') or not settings.INFINITY:
            settings.INFINITY = {"uri": "localhost:23817", "db_name": "default_db"}
        elif "uri" not in settings.INFINITY:
            settings.INFINITY["uri"] = "localhost:23817"
        if "db_name" not in settings.INFINITY:
            settings.INFINITY["db_name"] = "default_db"
        
        print(f"   Infinity URI: {settings.INFINITY.get('uri')}")
        print(f"   Database name: {settings.INFINITY.get('db_name')}")
        print("   ✓ Settings initialized")
        
        # Now import connection pool after settings are initialized
        from common.doc_store.infinity_conn_pool import INFINITY_CONN
        
        print("\n2. Getting connection pool...")
        # Refresh the connection pool after settings init
        from common.doc_store.infinity_conn_pool import INFINITY_CONN
        conn_pool = INFINITY_CONN.get_conn_pool()
        print(f"   ✓ Connection pool obtained: {type(conn_pool)}")
        
        print("\n3. Getting connection from pool...")
        inf_conn = conn_pool.get_conn()
        print(f"   ✓ Connection obtained: {type(inf_conn)}")
        
        print("\n4. Checking Infinity server status...")
        res = inf_conn.show_current_node()
        print(f"   Error code: {res.error_code}")
        print(f"   Server status: {res.server_status}")
        if res.error_code == 0 and res.server_status in ["started", "alive"]:
            print("   ✓ Infinity server is healthy")
        else:
            print(f"   ✗ Infinity server is not healthy: {res.error_code}, {res.server_status}")
            conn_pool.release_conn(inf_conn)
            return False
        
        print("\n5. Getting database...")
        db_name = settings.INFINITY.get("db_name", "default_db")
        print(f"   Database name: {db_name}")
        inf_db = inf_conn.create_database(db_name, ConflictType.Ignore)
        print(f"   ✓ Database obtained: {type(inf_db)}")
        
        # Release connection before creating table
        conn_pool.release_conn(inf_conn)
        print("   ✓ Connection released")
        
        print("\n6. Creating a test table...")
        test_table_name = f"test_table_{int(time.time())}"
        print(f"   Table name: {test_table_name}")
        
        # Get a fresh connection for table creation
        inf_conn = conn_pool.get_conn()
        inf_db = inf_conn.get_database(db_name)
        
        # Simple schema for testing
        test_schema = {
            "id": {"type": "varchar"},
            "content": {"type": "varchar"},
            "q_768_vec": {"type": "vector,768,float"}
        }
        
        print(f"   Schema: {list(test_schema.keys())}")
        print("   Attempting create_table...")
        
        start_time = time.time()
        try:
            inf_table = inf_db.create_table(
                test_table_name,
                test_schema,
                ConflictType.Ignore,
            )
            elapsed = time.time() - start_time
            print(f"   ✓ Table created successfully in {elapsed:.3f}s")
            print(f"   Table object: {type(inf_table)}")
            
            # Try to create an index on the vector field
            print("\n7. Creating vector index...")
            start_time = time.time()
            try:
                inf_table.create_index(
                    "q_vec_idx",
                    IndexInfo(
                        "q_768_vec",
                        IndexType.Hnsw,
                        {
                            "M": "16",
                            "ef_construction": "50",
                            "metric": "cosine",
                            "encode": "lvq",
                        },
                    ),
                    ConflictType.Ignore,
                )
                elapsed = time.time() - start_time
                print(f"   ✓ Vector index created successfully in {elapsed:.3f}s")
            except Exception as idx_err:
                elapsed = time.time() - start_time
                print(f"   ✗ Vector index creation failed after {elapsed:.3f}s")
                print(f"   Error type: {type(idx_err).__name__}")
                print(f"   Error message: {str(idx_err)}")
                traceback.print_exc()
            
            # Release connection
            conn_pool.release_conn(inf_conn)
            print("   ✓ Connection released after table creation")
            
            print("\n8. Verifying table exists...")
            inf_conn = conn_pool.get_conn()
            inf_db = inf_conn.get_database(db_name)
            try:
                table = inf_db.get_table(test_table_name)
                print(f"   ✓ Table exists and can be retrieved: {type(table)}")
            except Exception as get_err:
                print(f"   ✗ Failed to get table: {type(get_err).__name__}: {str(get_err)}")
            
            conn_pool.release_conn(inf_conn)
            
            print("\n9. Deleting test table...")
            inf_conn = conn_pool.get_conn()
            inf_db = inf_conn.get_database(db_name)
            start_time = time.time()
            try:
                inf_db.drop_table(test_table_name, ConflictType.Ignore)
                elapsed = time.time() - start_time
                print(f"   ✓ Table deleted successfully in {elapsed:.3f}s")
            except Exception as del_err:
                elapsed = time.time() - start_time
                print(f"   ✗ Table deletion failed after {elapsed:.3f}s")
                print(f"   Error type: {type(del_err).__name__}")
                print(f"   Error message: {str(del_err)}")
                traceback.print_exc()
            finally:
                conn_pool.release_conn(inf_conn)
            
            print("\n" + "=" * 80)
            print("✓ All tests passed!")
            print("=" * 80)
            return True
            
        except Exception as create_err:
            elapsed = time.time() - start_time
            print(f"   ✗ Table creation failed after {elapsed:.3f}s")
            print(f"   Error type: {type(create_err).__name__}")
            print(f"   Error message: {str(create_err)}")
            print("\n   Full traceback:")
            traceback.print_exc()
            
            # Try to release connection even on error
            try:
                conn_pool.release_conn(inf_conn)
                print("\n   ✓ Connection released after error")
            except:
                print("\n   ✗ Failed to release connection")
            
            print("\n" + "=" * 80)
            print("✗ Test failed during table creation")
            print("=" * 80)
            return False
            
    except Exception as e:
        print(f"\n✗ Fatal error: {type(e).__name__}: {str(e)}")
        traceback.print_exc()
        return False


if __name__ == "__main__":
    success = test_infinity_connection()
    sys.exit(0 if success else 1)

