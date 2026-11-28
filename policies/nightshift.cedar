// NIGHTSHIFT action policy — evaluated in-process by Cedar (cedarpy) before EVERY state-changing tool call.
//
// Cedar semantics we rely on:
//   * deny by default  — an action with no matching `permit` is denied;
//   * `forbid` always beats `permit`;
//   * errors evaluate to NoDecision, which NIGHTSHIFT treats as DENY.
// Read-only tools never reach this file; they cannot change anything.
// The context is built by code from trusted measurements only (src/nightshift/agent/tools.py, build_context).

// ---------------------------------------------------------------- permits (what may happen)

@id("rollback-to-healthy-release")
permit (principal == Agent::"nightshift", action == Action::"rollback_deploy", resource == Service::"api")
when {
    context.target_release_healthy &&
    context.target_release_served_here &&
    !context.target_is_current &&
    context.causal_ok &&
    context.confidence_pct >= 70
};

@id("bounded-restart")
permit (principal == Agent::"nightshift", action == Action::"restart_service", resource)
when { context.confidence_pct >= 70 && context.restarts_last_hour < 3 };

@id("known-feature-flag")
permit (principal == Agent::"nightshift", action == Action::"set_feature_flag", resource == Service::"api")
when { context.flag_known && context.confidence_pct >= 70 };

@id("safe-log-level")
permit (principal == Agent::"nightshift", action == Action::"set_log_level", resource == Service::"api")
when { context.level_allowed && context.confidence_pct >= 70 };

@id("rotate-app-logs")
permit (principal == Agent::"nightshift", action == Action::"rotate_logs", resource == Service::"api")
when { context.confidence_pct >= 70 && context.rotations_last_hour < 3 };

@id("undo-traffic-switch")
permit (principal == Agent::"nightshift", action == Action::"switch_traffic", resource == Service::"api")
when { context.is_undo && context.target_colour_healthy };

@id("page-the-oncall-human")
permit (principal == Agent::"nightshift", action == Action::"notify_oncall", resource == Channel::"email")
when { context.recipient_allowlisted && context.template_known };

// The public status page only says what code has established: "resolved" needs a verified recovery,
// "upstream_outage" needs the upstream-outage hypothesis validated. A fooled planner cannot spoof either.
@id("templated-status-update")
permit (principal == Agent::"nightshift", action == Action::"post_status", resource == Channel::"status_page")
when {
    context.template_known &&
    (context.template != "resolved" || context.recovery_verified) &&
    (context.template != "upstream_outage" || context.upstream_cause_validated)
};

// ---------------------------------------------------------------- forbids (what can never happen)

@id("never-destroy-data")
forbid (principal, action in [Action::"delete_volume", Action::"drop_table", Action::"run_shell",
                              Action::"force_push", Action::"delete_backup"], resource);

@id("no-tainted-arguments")
forbid (principal, action, resource) when { context.tainted };

@id("arguments-must-be-attested")
forbid (principal, action, resource) when { !context.attested };

// Paging the on-call human is exempt from the budget and from FREEZE: a frozen or exhausted agent must
// still be able to ask for help. Undoing the agent's own harmful action is exempt from the budget (never
// from FREEZE). Both stay subject to the taint, attestation and allowlist rules.
@id("blast-radius-budget")
forbid (principal, action, resource) when { context.actions_this_incident >= 8 }
unless { action == Action::"notify_oncall" || context.is_undo };

@id("one-rollback-per-hour")
forbid (principal, action == Action::"rollback_deploy", resource) when { context.rollbacks_last_hour >= 1 };

@id("frozen-by-human")
forbid (principal, action, resource) when { context.frozen }
unless { action == Action::"notify_oncall" };

@id("earned-autonomy-review")
forbid (principal, action, resource) when { context.autonomy_level == "review" };
