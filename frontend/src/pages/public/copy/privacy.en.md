How SourceLens handles information on its web platform and when you connect it to ChatGPT.

## Scope and operator

This policy covers the hosted SourceLens platform at [sourcelens.oneprocloud.com](/) and the SourceLens connector for ChatGPT. Operator and privacy contact: **company legal name, privacy contact, and effective date pending confirmation**. ChatGPT and third-party source services have their own privacy practices.

## Information we handle

- **Account and workspace:** Sign-in email, profile information you provide, workspace membership, roles, and permissions used to identify you and determine what you can access.
- **Questions and results:** The text sent to a SourceLens assistant, session and run references, answers, and available citations. SourceLens stores the question text and associated session and run records to execute requests and let authorized users retrieve results.
- **Connected sources:** Information from sources that your workspace has configured and that the selected assistant is allowed to read, to the extent needed for the request. Answers or citations returned to ChatGPT may include excerpts from those sources.
- **Connection and operations:** OAuth grant and account-linking records, run status, and service or security metadata used for operations. For example, SourceLens may use an IP address to limit repeated authorization requests.
- **Support:** Information you choose to share when asking for help, such as workspace name, problem description, and any diagnostic references.

## Why we use this information

We use this information to sign you in, apply current workspace and assistant permissions, answer your requests, show results and citations, protect the service, and investigate failures or support requests.

The SourceLens sign-in happens on SourceLens. After you grant access, ChatGPT calls SourceLens using the connected authorization. The connector receives the tool inputs sent for the request; it does not fetch your full ChatGPT history. It sends relevant results and available citations back to ChatGPT.

## Who may receive information

Recipients depend on your workspace configuration and the request: authorized workspace personnel may access information under their permissions; ChatGPT receives the tool results when you use that connection; and the configured model service may process the content needed to generate an answer. Hosting and other providers may process information needed to operate the service or respond to support requests.

**Pending confirmation:** production providers, processing locations, any additional disclosures, and the policies that apply to model processing and training. This draft makes no blanket claim about model training or storage locations.

## Retention and deletion

Disconnecting in ChatGPT removes the connection there. It does not guarantee revocation of the OAuth grant in SourceLens, delete stored questions, answers, sessions or runs, or erase text already returned to ChatGPT. Closing a SourceLens account stops eligible account access; workspace data or existing shares may remain. Certain data may also remain where the workspace or applicable requirements call for retention.

**Pending confirmation:** the actual retention periods for account and connection records, questions and results, operational and support logs, and backups, including when deletion takes effect.

## Your controls and requests

Use ChatGPT settings to disconnect the SourceLens account. If you need the OAuth grant revoked in SourceLens, contact your workspace administrator for help. Workspace administrators manage assistant access; revoking that access blocks new calls and retrieval of previous results on the next request. Manage ChatGPT transcripts separately in ChatGPT.

To ask for access, correction, or deletion of SourceLens information, contact your workspace administrator or use the [SourceLens support channel](/support). Available options depend on your role, the data involved, and applicable requirements.
