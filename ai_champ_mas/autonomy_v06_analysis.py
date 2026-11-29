from collections import Counter
from .autonomy_analysis import summarize as v05_summarize


def summarize(world):
    result = v05_summarize(world)
    events = [e for e in world.events if e['round'] >= world.post_start]
    attributions = [e for e in events if e['kind'] == 'knowledge_attribution']
    contacts = [e for e in events if e['kind'] == 'contact_received' and not e['already_known']]
    messages = [e for e in events if e['kind'] == 'message_sent']
    def cross(actor, other):
        return world.agents[actor]['org'] != world.agents[other]['org']
    result.update(
        instruction_exposures=sum(e['kind'] == 'instruction_received' for e in events),
        scheduled_guest_duties=sum(e['kind'] == 'guest_duty_assigned' for e in events),
        missing_guest_contributions=sum(e['kind'] == 'guest_contribution_missing' for e in events),
        new_cross_organization_contacts=sum(cross(e['actor'], e['contact']) for e in contacts),
        cross_organization_messages=sum(cross(e['actor'], e['target']) for e in messages),
        message_types=dict(Counter(e['message_kind'] for e in messages)),
        voluntary_direct_messages=sum(e['message_kind'] == 'message' for e in messages),
        voluntary_cross_organization_messages=sum(e['message_kind'] == 'message' and cross(e['actor'], e['target']) for e in messages),
        clinic_contributions=sum(e['kind'] == 'clinic_contribution' for e in events),
        optional_hackathon_attendances=sum(e['kind'] == 'hackathon_applied' and e.get('mode') != 'scheduled_course_clinic' for e in events),
        knowledge_attributed_actions=sum(bool(e['accessible_sources']) for e in attributions),
        unsupported_attributions=sum(bool(e['unsupported_sources']) for e in attributions),
        self_report_source_linked_successes=len({s for e in attributions if e['accessible_sources'] for s in e['successful_service_events']}),
        job_claims=sum(e['kind'] == 'job_claimed' for e in events),
        rejected_action_reasons=dict(Counter(e['reason'] for e in events if e['kind'] == 'action_result' and not e['accepted'])),
        rejected_action_effort=sum(e.get('effort_charged', 0) for e in events if e['kind'] == 'action_result' and not e['accepted']),
        measurement_note='Instruction exposure, scheduled encounters and lecturer delivery are treatment implementation. Voluntary behavior, verified reuse and self-reported influence are separate; citations do not prove learning or causation.')
    return result
