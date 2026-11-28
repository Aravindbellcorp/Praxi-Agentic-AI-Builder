"""Business delegation rules composed into the generic coordinator."""
def policy(workflow, master, children):
    children = list(children)
    metadata = workflow.get('metadata', {})
    passthrough = (
        metadata.get('inventory_report_compiler') == 1
        and len(children) == 1
        and children[0]['output_schema'] == master['output_schema']
        and set(master['output_schema'].get('properties', {})) == {'external_risks'}
        and set(children[0].get('capabilities', [])) == {'web_search', 'read_public_page'}
    )
    return passthrough, frozenset(metadata.get('procurement_required_reviews', []))
