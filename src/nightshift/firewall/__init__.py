"""The injection firewall: sanitise → detect (flag only) → quarantine-extract → taint-track.

Nothing in this package can authorise an action. It decides what the planner is allowed to SEE;
the policy engine decides what the agent is allowed to DO.
"""
