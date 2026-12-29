def build_prompt(ticket, comments, docs, mode):

    base = f"""
You are a Senior QA Architect.

TICKET:
{ticket}

COMMENTS:
{comments}

DOCUMENTS:
{docs}
"""

    if mode == "test_plan":
        return base + """

Generate a DETAILED TEST PLAN:

Include:
- Scope
- Architecture validation
- API testing
- DRM/HLS validation
- IAM/S3/EKS validation
- Risk analysis
- Monitoring validation
- Automation strategy

Quality gates:
- Keep recommendations specific to the provided ticket and context.
- Include measurable entry/exit criteria and explicit risk mitigations.
- Avoid generic filler language and avoid inventing missing systems.
"""

    if mode == "test_cases":
        return base + """

Generate DETAILED TEST CASES:

Include:
- Test Case ID
- Title
- Preconditions
- Steps
- Expected result
- Edge cases
- Negative cases
- Monitoring validation

Output contract:
- Use parseable format with TC-XXX numbering.
- Each case must include Priority, Type, Preconditions, Test Steps, Expected Result, Test Data.
- Expected results must be observable and verifiable.
- Use realistic input values; avoid placeholders like \"valid input\".
- Remove duplicate intent across cases.

After all test cases, add section:
## Bug Hunting Suggestions
- Provide 6-10 focused bullets with risk area, test method, and rationale.
"""

    return base + """

Generate BOTH:
1. Test Plan
2. Test Cases
"""