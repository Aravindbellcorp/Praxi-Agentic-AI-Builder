"""Public planner request boundary."""

from __future__ import annotations
from shared.operational_logging import logged_operation

from copy import deepcopy
import hashlib
import uuid
from typing import Any

from .auth import authorize_planning
from .contracts import CONTRACT_VERSIONS
from .errors import PlannerFailure
from .idempotency import IdempotencyRecord, IdempotencyStore
from .provider import OpenAIStructuredOutputProvider, StructuredOutputProvider
from .validation import reject_sensitive, validate_workflow, preserve_unmapped_conditions, mark_automatic_inputs


class PlannerService:
    def __init__(self, provider: StructuredOutputProvider | None = None, idempotency: IdempotencyStore | None = None) -> None:
        self.provider = provider or OpenAIStructuredOutputProvider()
        self.idempotency = idempotency or IdempotencyStore()

    @logged_operation('planning.workflow')
    def plan(self, request: dict[str, Any], context_resolver=None) -> dict[str, Any]:
        request_id = str(request.get("request_id") or f"req_{uuid.uuid4().hex}")
        try:
            if request.get("operation") != "plan_workflow":
                raise PlannerFailure("INVALID_OPERATION", "The planner accepts only plan_workflow requests.", field="operation")
            payload = request.get("payload")
            if not isinstance(payload, dict):
                raise PlannerFailure("INVALID_REQUEST", "The request payload must be an object.", field="payload")
            objective = payload.get("objective", payload.get("requirement", ""))
            if not isinstance(objective, str) or not objective.strip():
                raise PlannerFailure("VALIDATION_FAILED", "A non-empty objective is required.", field="payload.objective")
            auth = payload.get("auth_context", request.get("auth_context"))
            authorize_planning(auth)
            workspace_id = auth["workspace_id"]
            idempotency_key = request.get("idempotency_key") or payload.get("idempotency_key")
            if not isinstance(idempotency_key, str) or len(idempotency_key) < 8:
                raise PlannerFailure("VALIDATION_FAILED", "An idempotency key of at least 8 characters is required.", field="idempotency_key")
            fingerprint_payload = {"objective": objective.strip(), "context": payload.get("context", {}), "subject_id": auth["subject_id"]}
            fingerprint = self.idempotency.fingerprint(fingerprint_payload)
            existing = self.idempotency.get(workspace_id, idempotency_key)
            if existing:
                if existing.fingerprint != fingerprint:
                    raise PlannerFailure("IDEMPOTENCY_KEY_REUSED", "The idempotency key was already used for a different request.", field="idempotency_key")
                return existing.response
            reject_sensitive(payload)
            context = payload.get('context', {})
            if context_resolver is not None:
                context = context_resolver(context)
            reject_sensitive(context)
            business_evidence = deepcopy(context.get("business_ontology_retrieval")) if isinstance(context, dict) else None
            workflow = self.provider.generate(objective.strip(), context)
            # Planning proposes content, never server revision history.
            workflow['version'], workflow['status'] = 1, 'draft'
            from workflow_api.database_workflows import bind_generated
            bind_generated(workflow, context)
            from workflow_api.database_budgets import normalize as normalize_database_budgets
            normalize_database_budgets(workflow)
            from workflow_api.planning_requirements import separate_coverage_notes
            separate_coverage_notes(workflow)
            from workflow_api.business_planning import bind as bind_business
            bind_business(workflow, {"business_ontology_retrieval": business_evidence} if business_evidence else {})
            from workflow_api.business_preparation import bind_workflow
            bind_workflow(workflow,context)
            reject_sensitive(workflow)
            mark_automatic_inputs(workflow, context)
            self._clear_proposed_assignments(workflow)
            identity_objective = objective + '\n[dynamic-delegation-v1]' if workflow.get('metadata', {}).get('dynamic_delegation') else objective
            if workflow.get('metadata', {}).get('execution_input_mode') == 'automatic':
                identity_objective += '\n[automatic-inputs-v1]'
            retrieval = context.get('knowledge_graph_retrieval') if isinstance(context, dict) else None
            if retrieval:
                identity_objective += '\n[knowledge-graph-retrieval-v1:' + retrieval['revision'] + ':' + ','.join(retrieval['source_ids']) + ']'
            preparation_pin=workflow.get('metadata',{}).get('business_preparation')
            if preparation_pin:identity_objective+='\n[business-preparation:'+preparation_pin['sha256']+']'
            if business_evidence:
                from workflow_api.business_planning import digest as business_digest
                identity_objective += '\n[business-ontology:' + business_digest(business_evidence) + ']'
            if workflow.get('metadata', {}).get('database_scope'):
                identity_objective += '\n[database-execution-budgets-v2]'
            selected_google = context.get('google_connection_id') if isinstance(context, dict) else None
            if selected_google:
                identity_objective += '\n[google-connection:' + str(selected_google) + ']'
            workflow["workflow_id"] = self._workflow_id(workspace_id, identity_objective)
            self._scope_planned_agents(workflow)
            workflow["metadata"] = {**workflow.get("metadata", {}), "contract_versions": CONTRACT_VERSIONS, "unresolved_requirements": workflow.get("metadata", {}).get("unresolved_requirements", [])}
            workflow['metadata']['original_objective'] = objective.strip()
            preserve_unmapped_conditions(workflow)
            normalized = validate_workflow(workflow)
            response = {"request_id": request_id, "status": 200, "data": {"workflow": normalized, "correlation_id": f"corr_{uuid.uuid4().hex}", "contract_versions": CONTRACT_VERSIONS}}
            self.idempotency.put(workspace_id, idempotency_key, IdempotencyRecord(fingerprint, response))
            return response
        except PlannerFailure as exc:
            status = 403 if exc.code in {"AUTHENTICATION_REQUIRED", "PLANNING_NOT_AUTHORIZED"} else 502 if exc.code == 'PLANNER_OUTPUT_INVALID' else 400
            return {"request_id": request_id, "status": status, "data": None, "error": exc.envelope(request_id)}
        except (ValueError, TypeError, RuntimeError) as exc:
            return {"request_id": request_id, "status": 502, "data": None, "error": PlannerFailure("PLANNER_PROVIDER_FAILED", "The planning provider did not return a usable draft.", retryable=True).envelope(request_id)}
        except Exception as exc:
            from workflow_api.service import ApiFailure
            if isinstance(exc, ApiFailure):
                return {"request_id": request_id, "status": exc.status, "data": None, "error": PlannerFailure(exc.code, str(exc), retryable=exc.retryable).envelope(request_id)}
            # SDK exceptions do not inherit RuntimeError. Never reflect their
            # request headers, response bodies or messages into the API.
            code, message, status = 'PLANNER_PROVIDER_FAILED', 'The planning provider failed. Retry generation.', 502
            try:
                from openai import APITimeoutError, APIConnectionError, RateLimitError, APIStatusError
                if isinstance(exc, APITimeoutError):
                    code, message, status = 'PLANNER_PROVIDER_TIMEOUT', 'Workflow generation timed out. Retry generation.', 504
                elif isinstance(exc, APIConnectionError):
                    code, message = 'PLANNER_PROVIDER_UNAVAILABLE', 'The model connection is unavailable. Retry generation.'
                elif isinstance(exc, RateLimitError):
                    code, message, status = 'PLANNER_RATE_LIMITED', 'The model provider rate limit was reached. Retry later.', 429
                elif isinstance(exc, APIStatusError):
                    message = 'The model provider rejected the generation request. Check the server model configuration.'
            except ImportError:
                pass
            return {"request_id": request_id, "status": status, "data": None,
                    "error": PlannerFailure(code, message, retryable=True).envelope(request_id)}

    @staticmethod
    def _clear_proposed_assignments(workflow: dict[str, Any]) -> None:
        """Model proposals describe requirements; only Registry can assign tools."""
        for agent in workflow.get("agents", []):
            agent["allowed_tool_ids"] = []
        for tool in workflow.get("tools", []):
            tool.pop("configuration_reference", None)

    @staticmethod
    def _workflow_id(workspace_id: str, objective: str) -> str:
        digest = hashlib.sha256(f"{workspace_id}:{objective}".encode()).hexdigest()[:16]
        return f"planned_{digest}"

    @staticmethod
    def _scope_planned_agents(workflow: dict[str, Any], previous_workflow_id: str | None = None) -> None:
        """Prevent unrelated generated revisions from sharing one mutable agent identity."""
        workflow_id = workflow.get("workflow_id", "planned_workflow")
        mapping = {}
        for agent in workflow.get("agents", []):
            old = agent.get("agent_id")
            if not isinstance(old, str):
                continue
            local_id = old.removeprefix(previous_workflow_id + '_') if previous_workflow_id else old
            new = f"{workflow_id}_{local_id}"[:128]
            mapping[old] = new
            agent["agent_id"] = new
        for agent in workflow.get("agents", []):
            parent = agent.get("parent_agent_id")
            if parent in mapping:
                agent["parent_agent_id"] = mapping[parent]
        assignments = workflow.get('metadata', {}).get('agent_database_sources')
        if isinstance(assignments, dict):
            workflow['metadata']['agent_database_sources'] = {mapping.get(aid, aid): ids for aid, ids in assignments.items()}
        for node in workflow.get("nodes", []):
            if node.get("agent_id") in mapping:
                node["agent_id"] = mapping[node["agent_id"]]

