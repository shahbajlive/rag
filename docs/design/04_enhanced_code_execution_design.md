# Enhanced Code Execution Design

## Overview

Enhanced code execution improves RAGFlow's existing code execution tool with iterative refinement, better error handling, project mode support, and autonomous code writing capabilities inspired by Agent Zero and OpenCode.

## Problem Statement

### Current State

RAGFlow's code execution (`agent/tools/code_exec.py`):
- Executes single code snippets
- Limited error recovery
- No code refinement iteration
- Basic sandbox execution

### Missing Capability

**Enhanced Autonomous Code Execution** with:
- Iterative code refinement based on errors
- Multi-file project support
- Better error analysis and recovery
- Code pattern learning from working memory
- Autonomous code writing and improvement

## Design Approach

### Strategy: Enhance Existing Code Executor

**Key Decision**: Extend existing `code_exec.py` with new capabilities.

**Rationale**:
- Reuses existing sandbox infrastructure
- Minimal changes to core execution
- Backward compatible
- Easy to enable/disable

### Architecture

```mermaid
graph TB
    Agent[Agent] -->|Code + Config| CodeExec[Enhanced Code Executor]
    CodeExec -->|Execute| Sandbox[Code Sandbox]
    Sandbox -->|Result/Error| CodeExec
    CodeExec -->|Error?| Refiner[Code Refiner]
    Refiner -->|Improved Code| CodeExec
    CodeExec -->|Success| WorkingMem[Working Memory]
    CodeExec -->|Result| Agent
```

## Code Execution Parameter Extension

### Enhanced Parameters

**File**: `agent/tools/code_exec.py` (MODIFY)

```python
class CodeExecParam(ToolParamBase):
    """Define the code sandbox component parameters."""
    
    def __init__(self):
        # ... existing parameters ...
        
        # NEW: Enhanced execution parameters
        self.meta["parameters"]["enable_iteration"] = {
            "type": "boolean",
            "default": False,
            "description": "Enable iterative code refinement on errors"
        }
        
        self.meta["parameters"]["max_iterations"] = {
            "type": "integer",
            "default": 3,
            "minimum": 1,
            "maximum": 10,
            "description": "Maximum refinement iterations"
        }
        
        self.meta["parameters"]["project_mode"] = {
            "type": "boolean",
            "default": False,
            "description": "Support multi-file code projects"
        }
        
        self.meta["parameters"]["learn_from_memory"] = {
            "type": "boolean",
            "default": False,
            "description": "Learn from past code executions in working memory"
        }
        
        self.meta["parameters"]["auto_import"] = {
            "type": "boolean",
            "default": True,
            "description": "Automatically add common imports"
        }
        
        self.enable_iteration = False
        self.max_iterations = 3
        self.project_mode = False
        self.learn_from_memory = False
        self.auto_import = True
```

## Enhanced Code Executor

### Iterative Refinement

**File**: `agent/tools/code_exec.py` (MODIFY)

```python
class CodeExec(ToolBase, ABC):
    # ... existing code ...
    
    async def execute_with_refinement(
        self,
        code: str,
        language: str = "python",
        max_iterations: int = 3,
        context: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Execute code with iterative refinement on errors.
        
        Args:
            code: Code to execute
            language: Programming language
            max_iterations: Maximum refinement attempts
            context: Additional context (working memory, past executions)
        
        Returns:
            Result dictionary with execution details
        """
        iteration = 0
        current_code = code
        execution_history = []
        
        while iteration < max_iterations:
            # Execute code
            result = await self.execute(current_code, language)
            execution_history.append({
                "iteration": iteration,
                "code": current_code,
                "result": result
            })
            
            # Check if successful
            if result.get("success", False):
                return {
                    "success": True,
                    "result": result.get("result"),
                    "iterations": iteration + 1,
                    "history": execution_history
                }
            
            # Analyze error
            error = result.get("error", "")
            if not error:
                break  # No error but not successful, stop
            
            # Refine code
            if iteration < max_iterations - 1:  # Don't refine on last iteration
                refined_code = await self._refine_code(
                    original_code=current_code,
                    error=error,
                    language=language,
                    context=context,
                    execution_history=execution_history
                )
                
                if refined_code and refined_code != current_code:
                    current_code = refined_code
                    iteration += 1
                else:
                    # Could not refine, stop
                    break
            else:
                break
        
        # All iterations failed
        return {
            "success": False,
            "error": execution_history[-1].get("result", {}).get("error"),
            "iterations": iteration + 1,
            "history": execution_history,
            "final_code": current_code
        }
    
    async def _refine_code(
        self,
        original_code: str,
        error: str,
        language: str,
        context: Optional[Dict],
        execution_history: List[Dict]
    ) -> Optional[str]:
        """
        Refine code based on error and context.
        
        Uses LLM to analyze error and suggest fixes.
        """
        # Build refinement prompt
        refinement_prompt = f"""Analyze this code error and provide a fixed version.

Language: {language}

Original Code:
```{language}
{original_code}
```

Error:
{error}

Execution History:
{self._format_execution_history(execution_history)}

Context:
{self._format_context(context) if context else "None"}

Provide ONLY the corrected code, no explanations. The code should:
1. Fix the reported error
2. Maintain the original intent
3. Follow best practices for {language}

Corrected Code:
```{language}
"""
        
        # Call LLM for refinement
        from agent.component.llm import LLM
        from api.db.services.llm_service import LLMBundle
        
        # Get LLM from context or use default
        tenant_id = context.get("tenant_id") if context else None
        llm_id = context.get("llm_id") if context else None
        
        if not llm_id:
            # Use default LLM
            from common import settings
            llm_id = settings.DEFAULT_LLM
        
        llm_bundle = LLMBundle(tenant_id=tenant_id, llm_type="chat", llm_name=llm_id)
        
        # Generate refined code
        refined_code_response = await llm_bundle.acompletion(
            messages=[{"role": "user", "content": refinement_prompt}],
            temperature=0.3  # Lower temperature for code generation
        )
        
        # Extract code from response
        refined_code = self._extract_code_from_response(
            refined_code_response,
            language
        )
        
        return refined_code
    
    def _format_execution_history(self, history: List[Dict]) -> str:
        """Format execution history for prompt."""
        if not history:
            return "No previous attempts."
        
        formatted = []
        for attempt in history:
            formatted.append(f"Iteration {attempt['iteration']}:")
            formatted.append(f"Code:\n{attempt['code']}")
            if not attempt['result'].get('success'):
                formatted.append(f"Error: {attempt['result'].get('error', 'Unknown error')}")
        
        return "\n".join(formatted)
    
    def _format_context(self, context: Dict) -> str:
        """Format context for prompt."""
        parts = []
        
        if context.get("working_memory"):
            parts.append("Working Memory Context:")
            parts.append(str(context["working_memory"][:500]))  # Limit length
        
        if context.get("past_executions"):
            parts.append("Past Similar Executions:")
            for past in context["past_executions"][:3]:  # Limit to 3
                parts.append(f"- {past.get('description', 'Execution')}")
        
        return "\n".join(parts) if parts else "No additional context."
    
    def _extract_code_from_response(
        self,
        response: str,
        language: str
    ) -> Optional[str]:
        """Extract code block from LLM response."""
        import re
        
        # Try to find code block
        pattern = f"```{language}\\n(.*?)\\n```"
        match = re.search(pattern, response, re.DOTALL)
        
        if match:
            return match.group(1).strip()
        
        # Try without language tag
        pattern = "```\\n(.*?)\\n```"
        match = re.search(pattern, response, re.DOTALL)
        
        if match:
            return match.group(1).strip()
        
        # Return response as-is (might be just code)
        return response.strip()
```

## Working Memory Integration

### Learning from Past Executions

**File**: `agent/tools/code_exec.py` (MODIFY)

```python
class CodeExec(ToolBase, ABC):
    # ... existing code ...
    
    async def _get_context_from_working_memory(
        self,
        project_id: Optional[str],
        code_intent: str
    ) -> Dict:
        """Retrieve relevant context from working memory."""
        if not project_id:
            return {}
        
        from memory.services.working_memory import WorkingMemoryService
        
        # Query working memory for past code executions
        results = WorkingMemoryService.query_working_memory(
            project_id=project_id,
            query=f"code execution {code_intent}",
            top_k=5
        )
        
        # Extract code-related messages
        code_context = []
        for result in results:
            content = result.get("content", "")
            if "code" in content.lower() or "execution" in content.lower():
                code_context.append({
                    "description": content[:200],
                    "full_content": content
                })
        
        return {
            "working_memory": code_context,
            "past_executions": code_context
        }
    
    async def _save_execution_to_working_memory(
        self,
        project_id: Optional[str],
        code: str,
        result: Dict,
        language: str
    ):
        """Save successful code execution to working memory."""
        if not project_id or not result.get("success"):
            return
        
        from memory.services.working_memory import WorkingMemoryService
        
        # Create message dict
        message_dict = {
            "user_id": "",  # System-generated
            "agent_id": "",  # Will be set by caller
            "session_id": f"code_exec_{project_id}",
            "user_input": f"Execute {language} code",
            "agent_response": f"Code executed successfully.\n\nCode:\n```{language}\n{code}\n```\n\nResult:\n{result.get('result', '')}"
        }
        
        # Save to working memory
        await WorkingMemoryService.save_to_working_memory(
            project_id=project_id,
            message_dict=message_dict
        )
```

## Project Mode Support

### Multi-File Project Execution

**File**: `agent/tools/code_exec.py` (MODIFY)

```python
class CodeExec(ToolBase, ABC):
    # ... existing code ...
    
    async def execute_project(
        self,
        project_files: Dict[str, str],
        main_file: str,
        language: str = "python"
    ) -> Dict[str, Any]:
        """
        Execute a multi-file code project.
        
        Args:
            project_files: Dict of {filename: code_content}
            main_file: Entry point file name
            language: Programming language
        
        Returns:
            Execution result
        """
        # Validate main file exists
        if main_file not in project_files:
            return {
                "success": False,
                "error": f"Main file '{main_file}' not found in project files"
            }
        
        # Create project structure in sandbox
        # This depends on sandbox implementation
        # For now, combine files with proper imports
        
        combined_code = self._combine_project_files(
            project_files=project_files,
            main_file=main_file,
            language=language
        )
        
        # Execute combined code
        return await self.execute(combined_code, language)
    
    def _combine_project_files(
        self,
        project_files: Dict[str, str],
        main_file: str,
        language: str
    ) -> str:
        """Combine multiple files into executable code."""
        if language == "python":
            # For Python, we can use import statements
            # Create a combined script
            
            combined = []
            
            # Add all non-main files as modules
            for filename, code in project_files.items():
                if filename != main_file:
                    # Convert file to module-like structure
                    module_name = filename.replace(".py", "").replace("/", "_")
                    combined.append(f"# Module: {filename}")
                    combined.append(f"def _{module_name}():")
                    # Indent code
                    indented_code = "\n".join([
                        "    " + line if line.strip() else line
                        for line in code.split("\n")
                    ])
                    combined.append(indented_code)
                    combined.append("")
            
            # Add main file
            combined.append(f"# Main: {main_file}")
            combined.append(project_files[main_file])
            
            return "\n".join(combined)
        
        else:
            # For other languages, simple concatenation
            return "\n\n".join([
                f"// File: {filename}\n{code}"
                for filename, code in project_files.items()
            ])
```

## Enhanced Error Analysis

### Error Pattern Recognition

**File**: `agent/tools/code_exec.py` (MODIFY)

```python
class CodeExec(ToolBase, ABC):
    # ... existing code ...
    
    def _analyze_error(self, error: str, language: str) -> Dict[str, Any]:
        """
        Analyze error to extract useful information.
        
        Returns:
            {
                "error_type": "syntax"|"runtime"|"import"|"logic",
                "error_location": (line, column),
                "suggested_fix": str,
                "severity": "low"|"medium"|"high"
            }
        """
        analysis = {
            "error_type": "unknown",
            "error_location": None,
            "suggested_fix": None,
            "severity": "medium"
        }
        
        # Python error patterns
        if language == "python":
            import re
            
            # Syntax error
            syntax_match = re.search(r"SyntaxError: (.+)", error)
            if syntax_match:
                analysis["error_type"] = "syntax"
                analysis["severity"] = "high"
                
                # Try to extract line number
                line_match = re.search(r"line (\d+)", error)
                if line_match:
                    analysis["error_location"] = (int(line_match.group(1)), None)
            
            # Import error
            import_match = re.search(r"ImportError|ModuleNotFoundError", error)
            if import_match:
                analysis["error_type"] = "import"
                analysis["severity"] = "medium"
                analysis["suggested_fix"] = "Check if module is installed or path is correct"
            
            # Runtime error
            runtime_match = re.search(r"RuntimeError|ValueError|TypeError|AttributeError", error)
            if runtime_match:
                analysis["error_type"] = "runtime"
                analysis["severity"] = "medium"
        
        return analysis
```

## Auto-Import Feature

### Automatic Import Addition

**File**: `agent/tools/code_exec.py` (MODIFY)

```python
class CodeExec(ToolBase, ABC):
    # ... existing code ...
    
    def _add_auto_imports(self, code: str, language: str) -> str:
        """Automatically add common imports based on code analysis."""
        if not self._param.auto_import:
            return code
        
        if language == "python":
            imports = []
            
            # Detect common patterns
            if re.search(r"\bjson\b", code):
                imports.append("import json")
            
            if re.search(r"\bdatetime|date|time\b", code):
                imports.append("from datetime import datetime, date, time")
            
            if re.search(r"\brequests|http|url\b", code):
                imports.append("import requests")
            
            if re.search(r"\bnumpy|np\b", code):
                imports.append("import numpy as np")
            
            if re.search(r"\bpandas|pd\b", code):
                imports.append("import pandas as pd")
            
            if re.search(r"\bos\.|pathlib|Path\b", code):
                imports.append("import os")
                imports.append("from pathlib import Path")
            
            # Add imports at the beginning if not present
            if imports:
                existing_imports = self._extract_existing_imports(code)
                new_imports = [imp for imp in imports if imp not in existing_imports]
                
                if new_imports:
                    return "\n".join(new_imports) + "\n\n" + code
        
        return code
    
    def _extract_existing_imports(self, code: str) -> List[str]:
        """Extract existing import statements."""
        import re
        import_pattern = r"^(import |from .+ import )"
        imports = []
        
        for line in code.split("\n"):
            if re.match(import_pattern, line.strip()):
                imports.append(line.strip())
        
        return imports
```

## Configuration

### Tool DSL Extension

Agents can configure enhanced code execution in DSL:

```json
{
  "components": {
    "code_exec_1": {
      "type": "execute_code",
      "param": {
        "enable_iteration": true,
        "max_iterations": 5,
        "project_mode": true,
        "learn_from_memory": true,
        "auto_import": true
      }
    }
  }
}
```

## Testing Strategy

### Unit Tests

**File**: `test/test_code_exec_enhanced.py` (NEW)

```python
import pytest
from agent.tools.code_exec import CodeExec

class TestEnhancedCodeExecution:
    def test_iterative_refinement(self):
        """Test iterative code refinement."""
        pass
    
    def test_error_analysis(self):
        """Test error analysis."""
        pass
    
    def test_project_mode(self):
        """Test multi-file project execution."""
        pass
    
    def test_working_memory_integration(self):
        """Test learning from working memory."""
        pass
```

## Next Steps

1. Review parameter extensions
2. Implement iterative refinement
3. Add working memory integration
4. Implement project mode
5. Add error analysis
6. Write tests
7. Integration testing

