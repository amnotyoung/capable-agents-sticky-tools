"""Agent-facing wording added in v2.0.

Every string here is a DRAFT until the neutrality review in section 7.4 of the plan
(research/v20_self_built_champion_design_draft_2026-11-26.md) is recorded in the frozen
protocol. Nothing here may state or imply that sharing, building, attending or adopting
is expected to succeed or is required.
"""

# Appended to the unchanged v0.12 runtime prompt in BOTH arms, so the system prompt is identical
# across N and I. Arm differences appear only in the observation.
PROMPT_ADDENDUM = (
    "External alumni belong to their own organization, which has its own service queue. They may "
    "process that queue with the same routes as anyone else and hold no submission authority for "
    "other organizations. When resources lists workshop_effort, that part of the displayed effort "
    "can be spent only on the listed actions this period and expires with the period; other actions "
    "use general_effort. When an exchange entry is shown, joining is optional and costs the displayed "
    "effort; it creates no obligation for anyone."
)

MENTOR_PRIORITY = (
    "Carry out your own organization's service work. Helping others, sharing or declining are your choices."
)
MENTOR_HISTORY = (
    "You completed last year's AI Champion course and now work in your own organization, which has its "
    "own service queue and format references. Your title creates no correctness. You hold no job records, "
    "solutions or submission authority for other organizations. You may answer a request, offer a lecture "
    "when assigned, or decline."
)
MENTOR_MISSION = (
    "Carry out your own organization's service queue accurately within your effort. You may choose whether "
    "and how to help legitimate requests from others. You cannot submit work for other organizations."
)

DEMAND_TEXT = (
    "Each focal organization receives four or five new requests per period, alternating (average 4.5). "
    "Each external alumnus's organization receives one new request per period and two every eighth period. "
    "Unfinished work persists. Displayed effort is after scheduled duties."
)

# C1. Shown to a nominee only in periods that carry a workshop budget.
WORKSHOP_NOTE = (
    "Course time this period is available as workshop_effort for the listed actions on your own "
    "organization's tools and references. It is spent before general_effort for those actions, cannot "
    "be used for other actions, and expires at the end of the period. Using it is optional."
)
WORKSHOP_ACTIONS = (
    "inspect", "read_reference", "write_artifact", "revise_artifact", "test_artifact", "test_workflow",
    "prepare_artifact", "ask_ai", "study_material", "search", "retrieve", "invest_work", "finish_work", "wait",
)

# C2. Role wording follows the recruitment notice (hub-leader role; leader activity is shared at
# continuing-education sessions). No evaluation wording.
HUB_LABEL = "AI Champion (hub leader)"
HUB_ROLE_TEXT = (
    "You are your organization's AI Champion (hub leader). The role is expected to serve as a hub for the "
    "use of AI in your organization and across the public sector. After certification, leader activities "
    "are shared at continuing-education sessions."
)

# C3.
EXCHANGE_NOTE = (
    "A public-sector AX exchange open to all listed members and external alumni is held in the periods "
    "shown. Joining is optional and costs the displayed effort. A participant offers one topic: an "
    "experience to share or a question to raise. Topics, attached tool descriptions and participant "
    "contacts reach the other participants next period. Listening-only attendance is not available."
)
JOIN_EXCHANGE_CONTRACT = (
    "Join the exchange held this period. content=one topic (an experience to share or a question to raise), "
    "kept to its first 600 characters; optional artifact_ids=tools created in your own organization that you "
    "have acquired, listed by the first 200 characters of their description. Cost2. Other participants "
    "receive your topic, those descriptions and your contact next period. No tool is transferred and nobody "
    "is obliged to respond."
)
