# Log-based metrics for AgentOps observability (Intent vs. Outcome & Guardrail blocks)
resource "google_logging_metric" "guardrail_blocks" {
  name        = "${replace(var.service_name, "-", "_")}_${var.environment}_guardrail_blocks"
  description = "Counts prompt-injection and NO_GO alpine safety blocks from TrailSafetyPolicyPlugin."
  filter      = "jsonPayload.event_type=(\"GUARDRAIL_BLOCKED_PROMPT\" OR \"GUARDRAIL_BLOCKED_TOOL\")"

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }

  depends_on = [google_project_service.required_apis]
}

resource "google_logging_metric" "hitl_confirmations" {
  name        = "${replace(var.service_name, "-", "_")}_${var.environment}_hitl_confirmations"
  description = "Counts Human-in-the-Loop confirmation pauses for SAR float plans and hut permits."
  filter      = "jsonPayload.event_type=\"HITL_CONFIRMATION_REQUESTED\""

  metric_descriptor {
    metric_kind = "DELTA"
    value_type  = "INT64"
  }

  depends_on = [google_project_service.required_apis]
}
