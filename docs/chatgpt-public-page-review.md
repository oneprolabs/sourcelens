# SourceLens public pages: release review

The hosted SourceLens product at https://sourcelens.oneprocloud.com/ is the intended publishing surface.
The proposed URLs are implemented as anonymous review routes in the SourceLens frontend. The content is
a review draft and is not in force. Default release builds exclude both the routes and their copy.

| Page             | Proposed production URL                      | OpenAI listing field |
| ---------------- | -------------------------------------------- | -------------------- |
| Support          | `https://sourcelens.oneprocloud.com/support` | `supportURL`         |
| Privacy policy   | `https://sourcelens.oneprocloud.com/privacy` | `privacyPolicyURL`   |
| Terms of service | `https://sourcelens.oneprocloud.com/terms`   | `termsOfServiceURL`  |

## Scope for ChatGPT directory review

The [OpenAI submission guide](https://developers.openai.com/plugins/deploy/submission#automatically-provide-submission-and-review-information)
requires all three links for public MCP review, plus the product homepage (`websiteURL`). Use
public HTTPS URLs that identify the same publisher as the submission. These are SourceLens pages
for users; reviewer credentials, test cases, and the walkthrough belong in the separate review materials.

The [plugin privacy guidelines](https://developers.openai.com/plugins/plugin-guidelines#privacy-policy)
require the published policy to explain the categories of personal data collected, why it is used,
who receives it by category, how long it is kept, and what controls users have. Describe the actual
data exchanged with connected services. Keep the detailed provider and infrastructure inventory as
internal evidence for the policy. The support page needs a working contact route, and the terms
page needs approved terms that apply to the hosted SourceLens service.

## Review the pages locally

Run the frontend development server and open `/support`, `/privacy`, or `/terms`. For a local
preview of the build, run these commands from `frontend`:

```shell
npm run build -- --mode public-pages-preview
npm run preview -- --host 127.0.0.1
```

Each route defaults to English. Select **简体中文** or add `?lang=zh`. The copy for both editions
is maintained in [frontend/src/pages/public/copy](../frontend/src/pages/public/copy/).
Edit the Markdown for policy changes. Its opening paragraph introduces the page, and each level-two
heading appears in the page's contents list. GitBook's [contact](https://www.gitbook.com/contact),
[privacy](https://gitbook.com/docs/policies/privacy-and-security/statement), and
[terms](https://gitbook.com/docs/policies/terms) pages were used as structural references.

The preview omits visible draft labels. Do not deploy the review build. Once both editions are
approved, apply the confirmed updates and remove the preview gate in a release change. Verify the
three production pages and the homepage while signed out before updating the plugin manifest or submitting it.

## Content on each page

- **Support:** covers SourceLens sign-in, workspace access, assistants, results, and data requests.
- **Privacy policy:** serves as the general SourceLens privacy policy. The third-party integrations section describes the data exchanged with authorized applications and how disconnection affects existing records. The public copy does not name individual connector platforms. The general retention section distinguishes the 90-day run cleanup threshold from the retention of session messages.
- **Terms of service:** applies to the SourceLens platform and refers to third-party integrations in general. Changes to the operator identity or legal terms still require approval.

The six concise drafts use the company name, address, and privacy email published in the
[OnePro Cloud privacy policy](https://oneprocloud.com/privacy-policy). The privacy email is for
privacy requests only. The preview refers workspace users to their administrators, but still needs
a monitored public support channel before review. Add that channel to both support pages, along
with the approved effective dates for the privacy policy and terms. There are no placeholders in
the preview body; use the checklist below to track what is still missing.

## What to confirm before going live

Use this table for internal sign-off. Its evidence column describes what the team should verify;
the public pages need the resulting facts and commitments that apply to users.

| Owner                          | What needs an answer                                                                                                                                                                                                                                                                                                                                           | Completion evidence                                                                                                          |
| ------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| Company representative / Legal | Confirm that the company name and address in the drafts match the submission, that the privacy mailbox can handle SourceLens requests, and approve the effective date and directory publisher name.                                                                                                                                                            | Both languages use the same approved operator and contacts.                                                                  |
| Customer Support               | A monitored email or support portal, handling of access and deletion requests, and who backs up the mailbox.                                                                                                                                                                                                                                                   | A test request is received and can be routed to its owner. Publish response times only if the team has approved them.        |
| Engineering / Privacy          | For account and membership records, OAuth grants, sessions and runs, source data, usage, proxy and application logs, support records, and backups: actual fields and purpose, access, recipients, production processing locations, retention and deletion timing. Confirm model provider and any training terms against the live configuration and agreements. | A dated production data inventory and retention schedule support the wording. Token expiry is not a data retention deadline. |
| Legal / Product                | Account closure versus data removal, customer contract precedence and content rights, service commitments, suspension and termination, liability, applicable law and disputes.                                                                                                                                                                                 | Both language versions approved. No placeholders or internal review notes remain.                                            |
| Release owner                  | Choose production delivery for the approved pages, retain their cross-links, and verify all three canonical URLs plus the homepage in a signed-out browser.                                                                                                                                                                                                    | Public HTTPS, no login wall, no draft flags, correct publisher and working support; then fill the three listing fields.      |

## Product behavior checked for the drafts

- The [ChatGPT integration guide](chatgpt-integration.md) documents SourceLens sign-in and OAuth consent,
  current workspace and assistant permissions, grant-bound results, and the sandboxed assistant runtime.
- The [connector tools](../backend/lens/chatgpt/tools.py) accept a question and an optional session reference,
  start a run, and return run status or an answer with available citation information. They do not request a
  full ChatGPT transcript.
- The [account lifecycle guide](user-lifecycle-and-permissions.md) describes what account closure and member
  removal do. Disconnecting ChatGPT or withdrawing an assistant permission is distinct from deleting data.
  Disconnecting in ChatGPT must not be described as automatic SourceLens grant revocation: the prior
  production review found that the test grant could remain active after the ChatGPT UI disconnected.
  Text already returned to ChatGPT can remain visible there.
- The [OpenAI plugin guidelines](https://developers.openai.com/plugins/plugin-guidelines#4-privacy)
  call for accurate disclosures about collected data, purposes, recipients, retention, and user controls.
  The public URLs and review requirements are listed in the
  [submission guide](https://developers.openai.com/plugins/deploy/submission).
