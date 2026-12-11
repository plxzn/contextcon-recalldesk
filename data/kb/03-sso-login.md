# Runbook RB-SSO: Login loop and SAML errors

Applies to: OrbiPulse web app, SAML 2.0 and OIDC single sign-on
Owner: Platform Support (tier 2)
Last verified: 2026-11-26

## Symptoms
- The browser bounces between the IdP and OrbiPulse and lands back on the login page.
- Error `SAML_INVALID_SIGNATURE`, `SAML_CLOCK_SKEW`, or `missing_attribute: email`.
- One team can sign in while another cannot.

## First checks
1. **Admin > Security > SSO**: note the IdP entity id, the ACS URL, and the certificate expiry.
2. Reproduce in a private window and capture the SAML response (browser dev tools, `SAMLResponse`).
3. Confirm which users are affected (whole org, one group, one user).

## Known causes and fixes

### C1. Clock skew between IdP and OrbiPulse (SAML_CLOCK_SKEW)
Assertions are valid for 5 minutes. A drifted IdP host rejects every assertion.

Fix: sync the IdP host to NTP. As a temporary measure, raise the assertion validity to
10 minutes in the IdP, and revert after the clock is fixed.

### C2. Missing email attribute mapping (missing_attribute: email)
The NameID arrives, but `email` is not mapped, so provisioning fails with
`missing_attribute: email`.

Fix: map the IdP attribute `mail` (or `email`) to `email` in the SSO app configuration,
then re-run the connection test.

### C3. Expired IdP signing certificate (SAML_INVALID_SIGNATURE)
After a certificate rollover the old cert stays in OrbiPulse.

Fix: upload the new IdP certificate in **Admin > Security > SSO**, keep the old one for
24 hours for in-flight sessions, then remove it.

### C4. SP-initiated vs IdP-initiated mismatch (login loop)
Users who start from the IdP tile get a loop when the app is configured SP-initiated only.

Fix: enable **IdP-initiated login** for that app, or publish the OrbiPulse URL as the
only entry point.

## Escalate when
- The customer's IdP team will not share the SAML response and the error cannot be
  attributed. Ask for a HAR file and route to the identity specialist queue.
