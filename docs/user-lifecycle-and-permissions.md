# SourceLens account lifecycle and permission boundaries

This guide covers the product consoles and APIs. Django Admin and database access are separate operator privileges.
Public signup and self-service account closure are available only on deployments that include
the corresponding features tracked in [issue #827](https://github.com/oneprolabs/sourcelens/issues/827).

## Identity and scope

| Layer | What it controls | Boundary |
| --- | --- | --- |
| Account | Sign-in, personal profile, and personal credentials | Sign in by email. Profile editing cannot change the sign-in email, tenant membership, or roles. |
| Tenant membership | Tenant, membership state, and member or tenant administrator role | An account belongs to at most one tenant. A tenant may have several administrators; the first administrator has no separate owner role. |
| Platform role | Access to platform controls across tenants | Platform authority is separate from membership. A staff flag, a visible menu, or a legacy role does not grant tenant authority. |
| Groups and resource grants | Which assistants a member may use | Groups are tenant scoped. An assistant grant does not grant administrator privileges or access to another user's sessions. |
| Delegation | Temporary access for a platform administrator to configure one tenant | Bound to the operator, target tenant, and expiry. Ending the session, expiry, or tenant suspension removes access. It creates no membership. |

The server checks the caller, credential, tenant, target, and current state. Visibility alone does not grant permission to manage a resource.

## Account lifecycle

| Flow | Who and how | Result and boundaries |
| --- | --- | --- |
| Public signup | A visitor verifies their email when self-service registration is enabled. | The platform registration policy either creates a private tenant with a first administrator or admits a matching email domain to one tenant as a member. Existing eligible accounts keep their roles and tenants. Pending invitations, disabled accounts, and closed accounts cannot use signup to reactivate access. |
| Platform creation | A platform administrator creates a tenant with its name, slug, and first administrator's available email address. | The tenant stays pending until the first administrator accepts the invitation and sets a password. The invitation can be resent. Tenant restoration cannot bypass initial activation. |
| Join an existing tenant | A tenant administrator invites an email as a member or administrator, with optional groups. The recipient follows the link, sets a password, and signs in. | Opening the link does not accept the invitation. The current link expires and can be consumed only by successful acceptance. Invitations do not move an existing account or attach it to a second tenant. |
| Sign-in and recovery | The user signs in with email and password or an email code. The user or, for eligible members, the tenant administrator can request a password email. | Administrators cannot read or choose another member's password. A password lock still allows eligible users to sign in by email code. A reset does not activate an invitation or restore a disabled account. |
| Personal settings | The user edits their display name, language, or time zone and manages their password and personal Agent Tokens. | Sign-in email, roles, and tenant membership are read-only here. Signing out leaves the membership in place. |
| Tenant settings | The tenant administrator edits the name, description, contact email, language, time zone, or logo. | The contact email is separate from the sign-in email. The form does not change tenant slug, status, or ownership. |
| Manage members | An active tenant administrator manages invitations, roles, groups, status, password locks, and reset emails for their tenant. | They cannot disable themselves or demote or disable the last active administrator. They can choose to disable a member's tenant keys when disabling that member. |
| Hand over administration | Promote an active member under **Members** and confirm they can open the tenant console. The outgoing administrator can remain a co-administrator, become a member, or close their account. | Pending or disabled members do not satisfy the last-administrator check. This is a role change, with no automatic transfer of personal resources or credentials. |
| Close your account | An eligible tenant member uses **Settings → Account Profile** and confirms a dedicated email code. | The account is disabled, its membership removed, personal Agent Tokens revoked, and active keys it created for that tenant disabled. Tenant data and existing shares remain. The last active administrator must hand over first. Staff and platform identities cannot use this flow. |
| Delete a member | A tenant administrator previews the impact, confirms the target email, and completes removal. | This deletes the target account, can transfer its tenant assistants, and removes applicable sessions and shares. Self-deletion, protected platform identities, cross-tenant history, and active work are excluded. Changes to the reviewed impact require a new preview. |
| Suspend or restore a tenant | A platform administrator changes the status of an already activated tenant. | Suspension stops tenant-scoped access and API calls and ends delegation. Membership and data are kept. Restoration does not reactivate separately disabled or closed accounts. |

## Operation matrix

| Operation | Visitor | Member | Tenant administrator | Platform administrator | Platform delegation |
| --- | --- | --- | --- | --- | --- |
| Manage personal profile and credentials | — | Own | Own | Own | Delegation adds no personal account rights |
| Close account | — | Own | Own, after handover if required | — | — |
| Read published content | When public policy permits | According to visibility and share rules | Same | Same | Same, with target scope applied |
| Use tenant assistants | — | Tenant-wide assistants and private assistants they own or are granted | Assistants in their tenant, subject to execution state | Platform role alone confers no tenant use rights | Target tenant and specific feature rules |
| Read conversation and run content | Published content allowed for anonymous access | Own sessions or expressly shared content | Own sessions and authorized tenant run audit | Governance and usage summaries; no automatic cross-tenant session access | Target tenant audit when permitted |
| Read model usage statistics | — | — | Their tenant | Platform and all tenants in aggregate, without a user filter or cross-tenant call details | Target tenant only |
| Edit tenant settings, assistants, and connections | — | — | Within their tenant | Platform resources and governance only | Target tenant and supported configuration operations |
| Read member directory | — | — | Their tenant | Cross-tenant, read-only | — |
| Invite or change members and groups | — | — | Their tenant | First administrator invitation when creating or activating a pending tenant; no general member edit | — |
| Issue or manage tenant API keys | — | — | Issue and manage their tenant's keys | Audit, force disable, or revoke; no issuance | — |
| Create, suspend, or restore tenants; start or end delegation | Signup creates a tenant for a verified new account | — | — | Platform controls | Return to platform mode |

A platform administrator who also has a real tenant administrator membership can use **My Tenant** to operate under that membership. This differs from delegation and does not make the platform identity eligible for account closure.

Public sharing also checks deployment policy, assistant visibility, and the share's sign-in requirement. Tenant shares that require sign-in check the viewer's active membership and assistant access. A link grants only the share's published content, not the underlying session.

## State and credential distinctions

| State or credential | Effect |
| --- | --- |
| Invited | Accept the valid invitation and set a password before accessing the tenant. |
| Password locked | Password sign-in is blocked; eligible users may use an email code. An administrator can clear the lock. |
| Member disabled | Account and membership access are disabled. A tenant administrator may restore an eligible member who previously joined. Associated tenant keys are disabled only if the operator selected that option. |
| Tenant suspended | Tenant business access, public tenant content, and API calls are blocked. Individual accounts, memberships, and data remain. |
| Account closed | The disabled account record and historical data remain; the membership and access are removed. There is no self-service restore or re-registration with the same email. |
| Member deleted | A confirmed removal by another administrator, with targeted resource handling. This differs from reversible disablement and self-service account closure. |
| Personal Agent Token | Represents its owner and only reaches allowlisted assistant, question, run, and result APIs. It inherits current user access restrictions and cannot use settings, administration, or delegation APIs. |
| Tenant API key | Represents a tenant machine identity, scoped to all or selected tenant assistants. It can use allowlisted question APIs and access sessions it creates; it cannot operate human accounts or consoles. |

Platform administrators can set the registration policy in **Platform → Settings**. New installations default to **Invitation only**. Upgrades with existing accounts retain **Create a new tenant** until a platform administrator changes it. **Join an existing tenant** requires an active destination and exact, organization-owned email domains; it grants only the member role. List subdomains separately. Policy changes govern new admissions and leave existing memberships and invitations in place.

To join an existing tenant outside the public policy, accept that tenant's invitation before signing up independently. The product provides no self-service tenant transfer, account merge, or additional membership. Administration handover is done through role changes; there is no separate owner transfer or tenant shutdown action in personal settings. Account closure preserves data and does not unpublish shares. Withdraw shares before closing if needed, or request help from an authorized tenant administrator.

## Implementation references

- Identity and roles: [account models](../backend/accounts/models.py), [access](../backend/accounts/access.py), [permissions](../backend/accounts/permissions.py), [delegation](../backend/accounts/delegation.py).
- Entry and governance: [registration](../backend/accounts/services/registration.py), [invitations](../backend/accounts/services/tenant_invitations.py), [platform tenants](../backend/accounts/views/platform.py), [platform members](../backend/accounts/views/platform_members.py).
- Member and account lifecycle: [member management](../backend/accounts/services/member_management.py), [member deletion](../backend/accounts/services/member_deletion.py), [refresh tokens](../backend/accounts/serializers_login.py).
- Resource and credential limits: [assistant models](../backend/lens/models.py), [assistant configuration](../backend/lens/assistant_management.py), [run access](../backend/lens/run_access.py), [sharing policy](../backend/lens/public_share.py), [credential allowlists](../backend/core/settings/rest.py).
