"""Audited Identity/Entra/M365 and Email/Exchange dictionary entries with explained examples."""

from __future__ import annotations

from src.core.quick_tools_dictionary_types import DictionaryEntry

_ID_CAT = "Identity & Entra / M365"
_MAIL_CAT = "Email, Exchange & Security"


def _d(
    term: str,
    full_name: str,
    cat: str,
    where: str,
    plain: str,
    how: str,
    example: str,
    related: tuple[str, ...] = (),
    tags: tuple[str, ...] = (),
) -> DictionaryEntry:
    return DictionaryEntry(term, full_name, cat, where, plain, how, example, related, tags)


IDENTITY_AND_MAIL_ENTRIES: tuple[DictionaryEntry, ...] = (
    # =====================================================================
    # IDENTITY & ENTRA / M365 (25)
    # =====================================================================
    _d(
        "UPN",
        "User Principal Name",
        _ID_CAT,
        "Tab 1 (Entities), Tab 3 (JWT), Tab 7 (Commands {UPN})",
        "A user's primary login identifier in Microsoft 365, Entra ID, and hybrid Active Directory, formatted like an email address (username@domain). It is the username you type on Microsoft sign-in screens and pass to PowerShell Graph cmdlets.",
        "Unlike a user's display name or mail alias, a UPN must be globally unique across the entire Entra ID tenant. Best practice is matching UPN to Primary SMTP email so users only memorize one string — though in legacy AD environments they sometimes differ, causing confusion in tickets.",
        "UPN: alice.smith@contoso.com\n"
        "• 'alice.smith' = the account prefix inside the directory.\n"
        "• '@contoso.com' = the verified domain suffix (routing suffix in AD/Entra).\n"
        "In Tab 7, Get-MgUser -UserId 'alice.smith@contoso.com' targets Alice's cloud account directly. If Alice actually signs in as asmith@contoso.onmicrosoft.com while her email is alice.smith@contoso.com, her UPN and email do not match.",
        ("Entra ID (AAD)", "Object ID (oid)", "SAM / SamAccountName"),
        ("email", "login", "username", "userprincipalname"),
    ),
    _d(
        "GUID",
        "Globally Unique Identifier",
        _ID_CAT,
        "Tab 1 (Entities), Tab 2 (UUID v4), Tab 7 (Commands {GUID})",
        "A 128-bit identifier written as 32 hexadecimal characters split into 5 hyphen-separated groups (8-4-4-4-12). Microsoft systems use GUIDs so two objects, tenants, apps, or logs never collide even when generated independently around the world.",
        "Because names and email addresses can be renamed, Entra ID and Exchange rely on immutable GUIDs behind the scenes (Tenant ID, Object ID, App/Client ID, SKU ID, Correlation ID). Case does not matter — uppercase and lowercase represent the exact same GUID.",
        "40000000-0000-4000-8000-000000000001\n"
        "• 8 chars - 4 chars - 4 chars - 4 chars - 12 chars = 32 hex digits (0-9, a-f).\n"
        "• First character of the 3rd group ('4') indicates random UUID v4 format.\n"
        "Even if 'alice@contoso.com' marries and changes her UPN to 'alice.jones@contoso.com', her Entra Object ID GUID remains identical forever.",
        ("UUID v4", "Tenant ID (tid)", "Object ID (oid)"),
        ("identifier", "hex", "correlation"),
    ),
    _d(
        "UUID v4",
        "Universally Unique Identifier (Version 4)",
        _ID_CAT,
        "Tab 2 (IT Generators)",
        "The random version of a UUID/GUID standard defined in RFC 4122. 'UUID' (cross-platform standard) and 'GUID' (Microsoft's term) refer to the same 128-bit format; version 4 generates nearly all bits randomly rather than using hardware MAC addresses or timestamps.",
        "With 122 random bits, there are ~5.3×10^36 possible UUID v4 values — collision odds are astronomically small. T-Notes uses Python's standard uuid.uuid4() generator, producing lowercase canonical strings.",
        "4f2e1c90-8b3a-4d12-9a11-7e5f22c910ab\n"
        "• The '4' starting the 3rd block marks version 4 (random).\n"
        "• The '9' starting the 4th block matches RFC 4122 variant bits (8, 9, a, or b).\n"
        "Use it whenever you need a unique Correlation ID, test identifier, or ticket reference token.",
        ("GUID", "RFC Standards (1123/4122/5322)"),
        ("uuid", "rfc4122", "random"),
    ),
    _d(
        "Entra ID (AAD)",
        "Microsoft Entra ID (formerly Azure Active Directory)",
        _ID_CAT,
        "Tab 1, Tab 3 (JWT), Tab 6 (AADSTS), Tab 7 (Entra / M365)",
        "Microsoft's cloud identity and access management platform that authenticates users, devices, and apps for Microsoft 365, Azure, Teams, SharePoint, Intune, and thousands of SaaS apps via OAuth 2.0 / SAML / OIDC.",
        "Unlike on-premises Active Directory (which uses Kerberos, NTLM, LDAP, and Group Policy), Entra ID operates entirely over HTTPS web protocols and enforces security through Conditional Access, MFA, and RBAC. Old documentation and error codes still say 'AAD' or 'Azure AD' — it is the same service.",
        "Scenario: Alice opens Outlook Web on her laptop.\n"
        "1. Browser redirects to login.microsoftonline.com (Entra ID).\n"
        "2. Entra checks Alice's password, Conditional Access policies, and MFA.\n"
        "3. Entra issues a signed JWT access token allowing Outlook Web to read her Exchange Online mailbox.",
        ("AD", "CA (Conditional Access)", "AADSTS", "Tenant ID (tid)"),
        ("aad", "azure ad", "entra", "identity"),
    ),
    _d(
        "Tenant ID (tid)",
        "Entra ID Tenant Identifier",
        _ID_CAT,
        "Tab 1 (Company Strip), Tab 3 (JWT 'tid'), Tab 6 (AADSTS90002)",
        "The unique GUID representing a single customer's isolated Microsoft 365 / Entra ID organization ('tenant'). Every user, license, mailbox, policy, and app registration inside that company lives under this Tenant ID.",
        "MSPs manage dozens of customer tenants, so verifying the Tenant ID prevents connecting scripts or granting permissions in the wrong customer environment. In JWT tokens, the 'tid' claim names which tenant issued the token.",
        "Token claim: \"tid\": \"11111111-2222-4333-8444-555555555555\"\n"
        "• When you open Quick-Tools Tab 1 and highlight that GUID, the Company Match Strip compares it against your T-Notes Company Directory to immediately show which client it belongs to (e.g. 'Alpine Ski Resort [⭐ VIP]').",
        ("GUID", "Entra ID (AAD)", "Object ID (oid)", "JWT & Entra Claims"),
        ("tid", "tenant", "directory id"),
    ),
    _d(
        "Object ID (oid)",
        "Entra Directory Object Identifier",
        _ID_CAT,
        "Tab 1 (Entities & M365 Target), Tab 3 (JWT 'oid'), Tab 7 (Commands)",
        "The permanent, immutable GUID assigned to a specific object (user, group, device, or service principal) inside a single Entra ID tenant.",
        "Even when someone changes display name, email, or UPN, their Object ID stays the same. Audit logs and Graph API endpoints use 'oid' to avoid ambiguity. Note: the same person invited as a B2B guest to two tenants gets a different Object ID in each tenant.",
        "JWT claim: \"oid\": \"22222222-3333-4444-8555-666666666666\"\n"
        "• Use Get-MgUser -UserId '22222222-3333-4444-8555-666666666666' (Tab 7) to resolve who performed an action when an alert only records the raw GUID.",
        ("GUID", "UPN", "Tenant ID (tid)", "JWT & Entra Claims"),
        ("oid", "objectid", "user id"),
    ),
    _d(
        "AADSTS",
        "Azure Active Directory Security Token Service Error Prefix",
        _ID_CAT,
        "Tab 1 (Error Codes), Tab 6 (Error & Event Lookup)",
        "The standard prefix for authentication error codes returned by Microsoft Entra ID's Security Token Service (STS) whenever a sign-in, token request, MFA prompt, or OAuth consent fails.",
        "Error numbers follow loose families: 500xx = account/MFA/user state (locked, disabled, MFA required), 530xx = Conditional Access/device compliance, 650xx = OAuth consent, 700xx = app registration/client secrets, and 900xx = tenant/request routing.",
        "Error string: 'AADSTS53003: Access has been blocked by Conditional Access policies.'\n"
        "• 'AADSTS' = issued by Microsoft Entra ID login service.\n"
        "• '53003' = specific cause (Conditional Access block).\n"
        "Paste 'AADSTS53003' into Tab 6 for instant causes, checks, and remediation steps.",
        ("Entra ID (AAD)", "CA (Conditional Access)", "HRESULT"),
        ("sts", "error code", "sign-in"),
    ),
    _d(
        "CA (Conditional Access)",
        "Conditional Access Policy",
        _ID_CAT,
        "Tab 6 (AADSTS53003/53000/50131), Tab 7 (entra_ca_policies)",
        "Entra ID's 'if-then' Zero Trust policy engine that decides whether to allow, block, or require extra proof (MFA, compliant device) during every sign-in.",
        "Signals evaluated include WHO (user/group/role), WHERE (IP/country/Named Location), WHAT (target app/client protocol), and RISK (device compliance, sign-in risk). Policies can run in 'reportOnly' mode before being turned 'enabled'.",
        "Policy example: IF user = 'All Users' AND location != 'Office IPs' AND app = 'M365' → THEN Require MFA + Compliant Device.\n"
        "• Result: A user travelling on hotel Wi-Fi without Intune enrollment gets AADSTS53000 or AADSTS53003. Always check the Conditional Access tab of the specific Sign-In log event to see which exact policy said 'Failure'.",
        ("Entra ID (AAD)", "MFA", "Compliance State", "AADSTS"),
        ("conditional access", "ca", "zero trust", "geo-block"),
    ),
    _d(
        "MFA",
        "Multi-Factor Authentication",
        _ID_CAT,
        "Tab 6 (AADSTS50074/50076), Tab 7 (entra_mfa)",
        "Security requirement combining two or more distinct proofs of identity: something you know (password), something you have (Authenticator app, FIDO2 key, phone), or something you are (biometric/Face ID/fingerprint).",
        "Even if an attacker steals a password via phishing, MFA stops 99%+ of basic account takeovers. Avoid SMS/voice when possible (vulnerable to SIM-swapping); prefer Microsoft Authenticator number matching or FIDO2 passkeys.",
        "Ticket example: User hits AADSTS50076 ('MFA Challenge Required') on a new laptop.\n"
        "• Run Get-MgUserAuthenticationMethod (Tab 7) to check whether they still have a working Authenticator app registered before clearing or issuing a TAP.",
        ("TOTP", "FIDO2", "TAP", "CA (Conditional Access)"),
        ("2fa", "strong auth", "authenticator"),
    ),
    _d(
        "TOTP",
        "Time-Based One-Time Password",
        _ID_CAT,
        "Tab 6 (Error Lookup), Tab 7 (win_time_sync)",
        "The 6-digit rotating verification code (refreshing every 30 seconds) generated by authenticator apps like Microsoft Authenticator, Google Authenticator, or Authy using a shared secret key and the current UTC time.",
        "Because the code is mathematically calculated from the current Unix timestamp, a phone or PC whose clock drifts more than ~1–2 minutes off UTC will produce codes that the server rejects even though the app looks completely fine.",
        "Shared secret + current 30-second UTC window → HMAC hash → '482 910'.\n"
        "• If a user reports 'every 6-digit code says invalid', ask them to enable 'Set time automatically' on their phone (and check w32tm /query /status on Windows).",
        ("MFA", "NTP & Stratum", "UTC & ISO-8601"),
        ("otp", "6-digit", "authenticator"),
    ),
    _d(
        "FIDO2",
        "Fast Identity Online 2 (Passwordless Security Keys / Passkeys)",
        _ID_CAT,
        "Tab 7 (entra_mfa)",
        "A phishing-resistant hardware/passkey authentication standard (e.g. YubiKey or Windows Hello passkey) using public-key cryptography bound to the exact website domain.",
        "Because the browser verifies the exact origin domain (e.g. login.microsoftonline.com), a fake lookalike phishing page (login.mlcrosoftonline.com) cannot replay or steal a FIDO2 credential — even if the user clicks through.",
        "Alice taps her YubiKey and enters her PIN to sign into Microsoft 365.\n"
        "• Her private key never leaves the YubiKey; only a cryptographic signature bound to login.microsoftonline.com is sent to Entra ID.",
        ("MFA", "SSO", "TPM & NGC / BrokerPlugin"),
        ("yubikey", "passkey", "webauthn"),
    ),
    _d(
        "TAP",
        "Temporary Access Pass",
        _ID_CAT,
        "Tab 7 (entra_mfa)",
        "A time-limited, single-use or multi-use passcode generated by an Entra ID administrator to let a user sign in once and register/recover strong MFA methods (like a new phone or FIDO2 key) without lowering security.",
        "TAP satisfies Conditional Access MFA requirements temporarily (typically 1 hour to 24 hours). Once the user sets up their new Authenticator app or passkey, the TAP expires automatically.",
        "Scenario: Bob dropped his phone in a lake and has zero backup MFA methods.\n"
        "1. Verify Bob's identity via manager/HR callback.\n"
        "2. Issue a 1-hour single-use TAP in Entra ID.\n"
        "3. Bob signs in at aka.ms/mysecurityinfo with the TAP and registers his new phone.",
        ("MFA", "FIDO2", "SSPR"),
        ("temporary access pass", "bootstrap"),
    ),
    _d(
        "SSO",
        "Single Sign-On",
        _ID_CAT,
        "Tab 6 (AADSTS50058), Tab 7 (dsregcmd_status)",
        "Authentication experience allowing a user to sign in once and seamlessly access multiple apps (Outlook, Teams, SharePoint, CRM) without retyping their password for every service.",
        "On Windows devices joined to Entra ID (or Hybrid Joined), SSO is powered by the Primary Refresh Token (PRT) stored securely inside the TPM/Web Account Manager. In browsers, SSO relies on session cookies.",
        "You sign into Windows with Hello/password → open Edge → visit portal.office.com → it loads your inbox immediately with no password prompt.\n"
        "• When SSO breaks, run dsregcmd /status (Tab 7) and verify AzureAdPrt says YES.",
        ("PRT", "Hybrid Join vs Entra Joined (dsregcmd)", "OAuth 2.0"),
        ("single sign-on", "wam"),
    ),
    _d(
        "PRT",
        "Primary Refresh Token",
        _ID_CAT,
        "Tab 7 (dsregcmd_status)",
        "A long-lived cryptographic credential issued by Entra ID to an Entra-joined or Hybrid-joined Windows 10/11 device that silently powers SSO across desktop apps (Outlook, Teams, OneDrive) and browsers.",
        "The PRT is sealed to the device's TPM key and includes a device claim proving to Conditional Access that the user is coming from a corporate-managed device. If AzureAdPrt is NO, Outlook/Teams keep nagging for passwords and device-based CA policies fail.",
        "Output from dsregcmd /status:\n"
        "  SSO State\n"
        "    AzureAdPrt : YES\n"
        "    AzureAdPrtUpdateTime : 2026-12-25 11:02:14 UTC\n"
        "• If AzureAdPrt is NO, check system clock, connectivity to login.microsoftonline.com, and BrokerPlugin health (0x80090016).",
        ("SSO", "TPM & NGC / BrokerPlugin", "Hybrid Join vs Entra Joined (dsregcmd)"),
        ("refresh token", "azureadprt", "dsregcmd"),
    ),
    _d(
        "PHS",
        "Password Hash Synchronization",
        _ID_CAT,
        "Tab 6 (AADSTS50126)",
        "The default Microsoft Entra Connect sync method that securely hashes (double-salted SHA-256 of the AD NTLM hash) users' on-premises Active Directory passwords and pushes them to Entra ID roughly every 2 minutes.",
        "PHS lets hybrid users sign into M365 with the same password they use for Windows, while keeping cloud sign-in working even if your on-premises servers lose power or internet! Plaintext passwords never leave AD.",
        "Symptom: Alice changed her AD password on a DC and Windows login works, but M365 returns AADSTS50126.\n"
        "• Check Entra Connect Sync health — if the PHS sync service stalled, the new password hash hasn't reached Entra ID yet.",
        ("Entra Connect / DirSync", "Entra ID (AAD)", "AADSTS"),
        ("password hash sync", "sync"),
    ),
    _d(
        "Entra Connect / DirSync",
        "Microsoft Entra Connect (formerly Azure AD Connect / DirSync)",
        _ID_CAT,
        "Tab 6 (NDR 5.1.10), Tab 7 (entra_user)",
        "The synchronization agent installed on an on-premises Windows server that copies user accounts, groups, passwords (PHS), and proxyAddresses from local Active Directory into Entra ID / Microsoft 365.",
        "In a synced hybrid tenant, attributes like DisplayName, Mail, proxyAddresses, and AccountEnabled must be edited on-premises (ADUC / Exchange Management Shell) — cloud edits are blocked because 'OnPremisesSyncEnabled' is True.",
        "Output from Get-MgUser:\n"
        "  OnPremisesSyncEnabled : True\n"
        "• Means AD is the 'source of truth'. Trying to add an email alias directly in the M365 Admin Center fails until you update proxyAddresses in AD and wait for DirSync.",
        ("PHS", "AD", "UPN", "Entra ID (AAD)"),
        ("dirsync", "aadconnect", "hybrid sync"),
    ),
    _d(
        "B2B Guest",
        "Business-to-Business Guest User",
        _ID_CAT,
        "Tab 6 (AADSTS50020), Tab 7 (entra_user_guid)",
        "An external collaborator (contractor, vendor, partner) invited into your Entra ID tenant so they can access shared Teams channels or SharePoint sites using their own company email and credentials.",
        "Guest UPNs appear in Entra ID with an '#EXT#' marker and UserType = 'Guest'. They authenticate against their home tenant (or email OTP) and then get authorized against your tenant's Conditional Access and SharePoint permissions.",
        "Guest UPN example:\n"
        "  bob_partner.com#EXT#@contoso.onmicrosoft.com\n"
        "• If Bob clicks a SharePoint link and sees AADSTS50020 ('user does not exist in tenant'), he either hasn't accepted the B2B invite yet or his browser used the wrong cached account.",
        ("Entra ID (AAD)", "AADSTS", "UPN"),
        ("guest", "external", "ext#"),
    ),
    _d(
        "RBAC",
        "Role-Based Access Control",
        _ID_CAT,
        "Tab 6 (HTTP 403), Tab 7 (entra_groups)",
        "Permission design model where rights are assigned to named roles (e.g. Helpdesk Administrator, Exchange Administrator, Security Reader) rather than granting everyone Global Administrator.",
        "RBAC follows the Principle of Least Privilege: give techs only the exact permissions needed for their job. Note that having a Graph API permission scope consented does NOT override missing Entra/EXO RBAC role assignments.",
        "Example: A tech tries opening Exchange Message Trace and gets Access Denied / HTTP 403.\n"
        "• Rather than granting Global Admin, assign the scoped 'Exchange Administrator' or 'View-Only Recipients' RBAC role.",
        ("OAuth 2.0", "Microsoft Graph API", "HTTP Status Codes (4xx vs 5xx)"),
        ("roles", "permissions", "least privilege"),
    ),
    _d(
        "OAuth 2.0",
        "Open Authorization 2.0",
        _ID_CAT,
        "Tab 3 (JWT), Tab 6 (AADSTS65001/65004/7000215)",
        "The modern token-based authorization framework letting apps (Outlook, PowerShell, backup tools, SaaS) act on your behalf using scoped short-lived tokens instead of storing your actual password.",
        "Instead of handing out a user's password, an app requests specific scopes (e.g. User.Read, Mail.Read). After login + consent, Entra ID returns a signed JWT Access Token valid ~1 hour plus a Refresh Token.",
        "PowerShell prompt: Connect-MgGraph -Scopes 'User.Read.All','AuditLog.Read.All'\n"
        "• 'User.Read.All' = delegated OAuth scope requested.\n"
        "• If a user isn't allowed to approve it, Entra returns AADSTS65001 (Admin Consent Required).",
        ("JWT & Entra Claims", "Microsoft Graph API", "RBAC"),
        ("oauth", "consent", "scopes", "delegated"),
    ),
    _d(
        "Microsoft Graph API",
        "Microsoft Graph Unified REST API",
        _ID_CAT,
        "Tab 7 (Get-Mg* commands), Tab 6 (HTTP 429)",
        "Microsoft's single HTTPS REST API gateway (graph.microsoft.com) for reading and managing Entra ID, Users, Groups, Licensing, Sign-In Logs, Intune, Teams, SharePoint, and Mail.",
        "Every PowerShell cmdlet starting with 'Get-Mg*' (Microsoft.Graph SDK) is a wrapper sending HTTPS JSON requests to graph.microsoft.com. Heavy scripts can trigger HTTP 429 throttling and must respect the Retry-After header.",
        "PowerShell: Get-MgUser -UserId 'alice@contoso.com'\n"
        "• Behind the scenes calls: GET https://graph.microsoft.com/v1.0/users/alice@contoso.com with 'Authorization: Bearer <JWT>'.",
        ("OAuth 2.0", "HTTP & REST API", "HTTP Status Codes (4xx vs 5xx)", "RBAC"),
        ("graph", "get-mguser", "rest"),
    ),
    _d(
        "SKU & Service Plans",
        "Stock Keeping Unit (License Package) & Sub-Plans",
        _ID_CAT,
        "Tab 7 (entra_licenses)",
        "Microsoft 365 license bundle names (SKUs like SPE_E3 or O365_BUSINESS_PREMIUM) and the individual product features toggled inside each bundle (Service Plans like EXCHANGE_S_ENTERPRISE, TEAMS1, INTUNE_A).",
        "A user can hold a valid M365 license SKU while still missing a mailbox or Teams if that specific Service Plan checkbox was toggled off or is stuck in 'PendingProvisioning'.",
        "Get-MgUserLicenseDetail output:\n"
        "• SkuPartNumber = 'SPB' (Microsoft 365 Business Premium).\n"
        "• Inside ServicePlans: 'EXCHANGE_S_STANDARD' = Success, 'TEAMS1' = Disabled (explains why Teams says 'missing license'!).",
        ("Microsoft Graph API", "EXO"),
        ("sku", "license", "serviceplan"),
    ),
    _d(
        "SSPR",
        "Self-Service Password Reset",
        _ID_CAT,
        "Tab 6 (Event 4723)",
        "Microsoft 365 portal (passwordreset.microsoftonline.com) enabling users who forgot their password or locked themselves out to securely verify via MFA and reset their own password without calling helpdesk.",
        "For hybrid AD users, SSPR Password Writeback pushes the new password back into on-premises Active Directory in real time — preventing PHS mismatch.",
        "Ticket tip: When Bob resets his password via SSPR and can't sign into Windows right after, check whether Password Writeback is enabled and healthy.",
        ("MFA", "PHS", "TAP"),
        ("password reset", "writeback"),
    ),
    _d(
        "App Registration (Client ID & Secret)",
        "Entra ID Application Identity",
        _ID_CAT,
        "Tab 6 (AADSTS700016/7000215), Tab 3 (JWT 'appid')",
        "The cloud identity object representing a custom script, backup appliance, SSO integration, or API tool inside Entra ID. It holds a public Client ID (GUID) and authenticates using a Certificate or Client Secret.",
        "Two classic mistakes break automations: (1) confusing the Secret ID (a harmless display GUID) with the actual Secret Value (shown only ONCE at creation), and (2) forgetting to rotate the secret before its expiration date (AADSTS7000215).",
        "Automation config:\n"
        "• TenantId = '11111111-...' (which company).\n"
        "• ClientId (appid) = 'aaaaaaaa-...' (which app).\n"
        "• ClientSecret Value = '8Q~abc...' (password — expires in 6–24 months!).",
        ("Tenant ID (tid)", "OAuth 2.0", "AADSTS"),
        ("clientid", "appid", "secret", "service principal"),
    ),
    _d(
        "Identity Protection (Risky User)",
        "Entra ID Identity Protection Risk Signals",
        _ID_CAT,
        "Tab 7 (entra_risky)",
        "Microsoft's automated anomaly-detection engine that flags accounts showing leaked credentials, impossible travel, anonymous TOR/VPN sign-ins, or malware-linked IPs.",
        "Assigns a RiskLevel (low / medium / high) and RiskState (atRisk / confirmedCompromised / remediated / dismissed). Conditional Access can automatically force MFA or password change when risk spikes.",
        "Output from Get-MgRiskyUser:\n"
        "  alice@contoso.com | RiskLevel: high | RiskState: atRisk\n"
        "• Immediately check Recent User Sign-Ins (Tab 7), inbox forwarding rules, and confirm travel with Alice before dismissing risk.",
        ("CA (Conditional Access)", "BEC", "SOC & IR"),
        ("risky user", "impossible travel", "atRisk"),
    ),
    _d(
        "JWT & Entra Claims",
        "JSON Web Token & Identity Claims (iat, nbf, exp, scp, roles, amr, azp, aud, iss)",
        _ID_CAT,
        "Tab 1 (JWTs), Tab 3 (JWT / Entra Inspector)",
        "A signed, Base64URL-encoded 3-part credential (header.payload.signature) proving a user's or app's identity and permissions to APIs like Microsoft Graph or Exchange Online. Claims are the JSON key-value facts inside the payload.",
        "Tab 3 decodes Header + Payload offline (never verifying signatures or sending tokens online) and formats timestamps: iat = Issued At, nbf = Not Before, exp = Expires At. Key claims: iss (issuer), aud (target API), appid/azp (calling app), scp (delegated user scopes), roles (app-only permissions), amr (auth methods used, e.g. 'pwd' + 'mfa').",
        "eyJhbGciOiJSUzI1NiJ9.eyJ1cG4iOiJhbGljZUBjb250b3NvLmNvbSIsInNjcCI6IlVzZXIuUmVhZCIsImFtciI6WyJwd2QiLCJtZmEiXSwiZXhwIjoxNzAwMDAzNjAwfQ.<sig>\n"
        "• Part 1 (Header): alg='RS256' (signing algorithm).\n"
        "• Part 2 (Payload): Alice signed in with pwd+mfa, granted delegated scope User.Read, valid until exp.\n"
        "• Part 3 (Signature): cryptographic seal preventing tampering.\n"
        "If an API returns HTTP 403, compare 'scp'/'roles' against the API's required permission!",
        ("OAuth 2.0", "Base64 & Base64URL", "Tenant ID (tid)", "Object ID (oid)"),
        ("jwt", "iat", "nbf", "exp", "scp", "roles", "amr", "azp", "aud", "iss", "appid", "bearer"),
    ),

    # =====================================================================
    # EMAIL, EXCHANGE & SECURITY (26)
    # =====================================================================
    _d(
        "EXO",
        "Exchange Online",
        _MAIL_CAT,
        "Tab 6 (Exchange / SMTP), Tab 7 (Exchange Online)",
        "Microsoft 365's cloud-hosted email, calendar, and contacts server platform replacing on-premises Exchange Server. Managed in PowerShell using ExchangeOnlineManagement cmdlets (Get-EXOMailbox, Get-MessageTrace, Get-InboxRule).",
        "Every licensed Exchange user gets a mailbox (50 GB or 100 GB depending on plan), while Shared Mailboxes under 50 GB require no license. Notice 'Get-EXOMailbox' is the faster modern v3 REST cmdlet replacing legacy 'Get-Mailbox'.",
        "Get-EXOMailbox -Identity 'ap@contoso.com' -Properties ArchiveStatus\n"
        "• Confirms RecipientTypeDetails (UserMailbox vs SharedMailbox) and whether Online Archive is enabled.",
        ("EOP", "OST", "OWA", "NDR"),
        ("exchange", "exo", "mailbox", "get-exomailbox"),
    ),
    _d(
        "EOP",
        "Exchange Online Protection",
        _MAIL_CAT,
        "Tab 5 (Email Headers), Tab 6 (5.7.708)",
        "Microsoft's cloud email security gateway that sits in front of every Exchange Online mailbox, filtering inbound and outbound mail for spam, malware, spoofing, phishing, and reputation blocks.",
        "EOP inspects incoming SMTP traffic, checks SPF/DKIM/DMARC/CompAuth, stamps 'X-Forefront-Antispam-Report' headers (SCL, BCL, SFV, CIP), and decides whether to Deliver, Junk, Quarantine, or Reject.",
        "When you read headers in Tab 5 and see 'SCL:5;SFV:SPM', EOP stamped the email as spam (likely routed to Junk Email or Quarantine rather than Inbox).",
        ("SCL", "SFV (NSPM/SPM/SKS/BLK)", "SPF", "DMARC"),
        ("exchange online protection", "antispam", "gateway"),
    ),
    _d(
        "OWA",
        "Outlook on the Web (formerly Outlook Web App)",
        _MAIL_CAT,
        "Tab 5 (Header Help)",
        "The browser-based Exchange Online email client at outlook.office.com. It talks straight to EXO with no local OST cache file.",
        "OWA is the fastest diagnostic isolation tool in Outlook tickets: if mail arrives, sends, and searches fine in OWA but fails in desktop Outlook, the problem is the local PC/profile/OST/add-in — NOT Microsoft 365!",
        "Triage rule: 'Outlook says Disconnected' → open outlook.office.com in InPrivate. If OWA works, repair the local Outlook profile/OST or check cached credentials instead of modifying EXO.",
        ("OST", "EXO"),
        ("outlook web", "owa", "webmail"),
    ),
    _d(
        "OST",
        "Offline Storage Table",
        _MAIL_CAT,
        "Tab 6 (0x80070070)",
        "The local cached copy of your Exchange Online / M365 mailbox stored on your Windows PC (%LOCALAPPDATA%\\Microsoft\\Outlook\\*.ost) so Outlook works fast and offline.",
        "Because the true source of data lives in Exchange Online, an OST file can safely be renamed/rebuilt to fix corruption, sync glitches, or bloated disk space (default cap is 50 GB in Outlook). Warning: never confuse OST with PST (which holds local-only data!).",
        "Symptom: Outlook freezes or C: drive hits 0x80070070 disk full.\n"
        "• Check *.ost file size — a 48 GB cached mailbox + large shared mailboxes easily fills a 256 GB SSD. Reducing 'Download email for the past' to 6–12 months shrinks it immediately.",
        ("OWA", "EXO", "Online Archive"),
        ("outlook cache", "ost", "pst"),
    ),
    _d(
        "DL",
        "Distribution List (Distribution Group)",
        _MAIL_CAT,
        "Tab 6 (NDR 5.7.1)",
        "An email group address (like allstaff@contoso.com or sales@contoso.com) that forwards a single message to every member's inbox — without creating its own separate mailbox.",
        "By default in Exchange Online, DLs block external senders ('Require that all senders are authenticated'). When an outside customer emails an internal-only DL, they immediately get NDR 550 5.7.1.",
        "External vendor emails accounting@contoso.com and receives '550 5.7.1 Delivery not authorized'.\n"
        "• Check whether accounting@ is a Distribution List missing external-sender permission (or convert it to a Shared Mailbox if replies/history are needed).",
        ("NDR", "EXO"),
        ("distribution list", "distribution group"),
    ),
    _d(
        "SMTP & ESMTPS",
        "Simple Mail Transfer Protocol (and Encrypted Extended SMTP)",
        _MAIL_CAT,
        "Tab 4 (Ports 25/587), Tab 5 (Received Hops), Tab 6 (NDR)",
        "The internet standard protocol used to send and relay emails between mail servers (TCP port 25) and from client apps/printers to mail servers (TCP port 587). ESMTPS means Extended SMTP encrypted with TLS.",
        "Reading 'with ESMTPS' in a Received header confirms the hop was encrypted in transit. Plain 'with SMTP' over the public internet means the message travelled unencrypted between those two relays.",
        "Hop line: Received: from edge.sender.com by mx.outlook.com with ESMTPS; ...\n"
        "• 'ESMTPS' = TLS-encrypted SMTP transfer (good!).\n"
        "• Port 25 = server-to-server MX delivery · Port 587 = authenticated submission.",
        ("TLS & SSL", "MX Record", "SMTP AUTH"),
        ("smtp", "esmtps", "port 25", "port 587"),
    ),
    _d(
        "SMTP AUTH",
        "Authenticated SMTP Client Submission",
        _MAIL_CAT,
        "Tab 6 (NDR 5.7.57)",
        "Method where a device, copier, or legacy app logs into Exchange Online on smtp.office365.com:587 using a mailbox username and password (or OAuth) to send emails.",
        "Microsoft disables Basic SMTP AUTH by default because attackers abuse it for password spraying and spam relay. If a scanner fails with 5.7.57, prefer OAuth, Microsoft's High Volume Email (HVE), or Direct Send over enabling SMTP AUTH tenant-wide.",
        "Error from office copier: '535 5.7.57 Client was not authenticated to send anonymous mail'.\n"
        "• If legacy SMTP AUTH is truly required, enable it ONLY on that dedicated single service mailbox (never tenant-wide).",
        ("SMTP & ESMTPS", "Direct Send & HVE", "MFA"),
        ("5.7.57", "smtp.office365.com", "scan to email"),
    ),
    _d(
        "Direct Send & HVE",
        "Exchange Online Direct Send & High Volume Email",
        _MAIL_CAT,
        "Tab 6 (NDR 5.7.57)",
        "Microsoft 365 alternatives to Basic SMTP AUTH for printers, copiers, and internal alert systems that need to send emails reliably without exposing user passwords.",
        "Direct Send sends unauthenticated mail on port 25 straight to your tenant's MX endpoint (internal recipients only, sender IP MUST be listed in your SPF record!). HVE provides dedicated internal high-throughput submission.",
        "Scanner sends to contoso-com.mail.protection.outlook.com:25 with From: scanner@contoso.com.\n"
        "• Add the office static WAN IP to contoso.com's SPF record (Tab 4) so EOP doesn't junk the scans.",
        ("SMTP AUTH", "SPF", "MX Record"),
        ("direct send", "hve", "copier"),
    ),
    _d(
        "NDR",
        "Non-Delivery Report (Bounce-Back Message)",
        _MAIL_CAT,
        "Tab 1 (Error Codes), Tab 6 (Exchange / SMTP)",
        "The automatic diagnostic email ('Undeliverable: ...') sent back when a mail server rejects or fails to deliver a message, containing a 3-digit code (4xx/5xx) and an enhanced status code (e.g. 5.2.2, 5.7.1).",
        "First digit matters most: 4.x.x = temporary failure (server retries automatically, e.g. 4.4.7 delay, 4.7.500 rate limit). 5.x.x = permanent failure (stopped immediately, e.g. 5.1.1 user unknown, 5.2.2 mailbox full, 5.7.23 SPF failed).",
        "NDR snippet: '550 5.7.515 Access denied, sending domain fails DMARC'\n"
        "• 550 = permanent rejection.\n"
        "• 5.7.515 = enhanced code (look it up straight in Tab 6!).",
        ("EXO", "SPF", "DMARC", "DKIM"),
        ("bounce", "undeliverable", "550", "enhanced status"),
    ),
    _d(
        "DBEB",
        "Directory-Based Edge Blocking",
        _MAIL_CAT,
        "Tab 6 (NDR 5.4.1)",
        "An Exchange Online security feature that drops email addressed to unknown/non-existent recipients RIGHT at Microsoft's front door — before wasting filtering resources or triggering backscatter spam.",
        "DBEB checks the recipient SMTP address against synced Entra ID / EXO objects. If your domain is marked 'Authoritative' and the address doesn't exist in M365, DBEB instantly replies with 550 5.4.1 Access Denied.",
        "Symptom: Migration weekend — half the mailboxes are still on-prem, and external mail to them bounces with '550 5.4.1 Recipient address rejected: Access denied'.\n"
        "• Reason: Accepted Domain was switched to Authoritative too early instead of Internal Relay.",
        ("Authoritative vs Internal Relay", "NDR", "EOP"),
        ("5.4.1", "directory based edge blocking"),
    ),
    _d(
        "Authoritative vs Internal Relay",
        "Exchange Online Accepted Domain Types",
        _MAIL_CAT,
        "Tab 6 (NDR 5.4.1 / 5.4.14), Tab 7 (exo_accepted)",
        "Setting on each domain registered in Exchange Online telling Microsoft whether ALL mailboxes live in M365 ('Authoritative') or whether some mailboxes still live on another mail server ('Internal Relay').",
        "Choosing the wrong type causes two classic outages: Authoritative when mail still lives on-prem bounces with 5.4.1 (DBEB), while Internal Relay without a matching connector bounces endlessly in a 5.4.14 mail loop.",
        "Run Get-AcceptedDomain (Tab 7):\n"
        "• Cloud-only tenant → DomainType MUST be 'Authoritative'.\n"
        "• Hybrid/split delivery → 'InternalRelay' + an explicit Outbound Connector pointing to the on-prem/partner host.",
        ("DBEB", "Mail Loop (Hop Count)", "EXO"),
        ("accepted domain", "authoritative", "internal relay"),
    ),
    _d(
        "SPF",
        "Sender Policy Framework",
        _MAIL_CAT,
        "Tab 4 (DNS SPF), Tab 5 (Email Headers), Tab 6 (5.7.23)",
        "A DNS TXT record published on your domain listing every IP address and third-party mail service (Microsoft 365, Mailchimp, SendGrid, ERP) allowed to send email claiming to be from your domain.",
        "Receiving servers check the sending server's IP against the MAIL FROM / Return-Path domain's SPF record. Two strict rules: (1) A domain may have ONLY ONE 'v=spf1' record (two causes permerror!), and (2) maximum 10 DNS lookup mechanisms ('include:', 'a', 'mx').",
        "TXT record: v=spf1 include:spf.protection.outlook.com ip4:203.0.113.5 -all\n"
        "• v=spf1 = identifies this TXT string as an SPF record.\n"
        "• include:... = authorizes Microsoft 365 servers.\n"
        "• ip4:203.0.113.5 = authorizes your office copier/static IP.\n"
        "• -all = hard fail anything not listed (~all = soft fail).",
        ("DKIM", "DMARC", "TXT Record", "From vs Return-Path vs Reply-To"),
        ("v=spf1", "sender policy", "softfail", "permerror", "neutral", "temperror"),
    ),
    _d(
        "DKIM",
        "DomainKeys Identified Mail",
        _MAIL_CAT,
        "Tab 4 (DNS DKIM), Tab 5 (Email Headers), Tab 7 (exo_dkim)",
        "A cryptographic digital signature added automatically to outbound email headers by your sending mail server (Microsoft 365 uses selectors 'selector1' and 'selector2'), proving the message wasn't altered in transit and truly came from your domain.",
        "The signing server stamps a signature using a private key; receiving servers fetch the matching public key via DNS CNAME/TXT at '<selector>._domainkey.<domain>'. Unlike SPF, DKIM survives email forwarding because the signature travels inside the message.",
        "DNS lookup (Tab 4 → DKIM, selector 'selector1'):\n"
        "  selector1._domainkey.contoso.com → CNAME → selector1-contoso-com._domainkey.contoso.onmicrosoft.com\n"
        "• If that CNAME is missing, M365 cannot enable DKIM signing and DMARC alignment fails when messages are forwarded.",
        ("SPF", "DMARC", "CNAME Record", "ARC"),
        ("selector1", "domainkey", "dkim=pass", "dkim=fail"),
    ),
    _d(
        "DMARC",
        "Domain-based Message Authentication, Reporting & Conformance",
        _MAIL_CAT,
        "Tab 4 (DNS DMARC), Tab 5 (Email Headers), Tab 6 (5.7.515)",
        "A DNS TXT policy published at '_dmarc.<domain>' that tells receiving mail servers (Gmail, Yahoo, M365) what to DO if BOTH SPF and DKIM fail or don't align with the visible 'From:' domain: monitor (p=none), junk (p=quarantine), or block (p=reject).",
        "Alignment is the key difference from standalone SPF/DKIM: the domain that passes SPF (Return-Path) OR DKIM (d= signature) must match the visible 'From:' domain the user sees! Without DMARC, attackers can spoof your executive's From address.",
        "TXT at _dmarc.contoso.com:\n"
        "  v=DMARC1; p=quarantine; pct=100; rua=mailto:dmarc@contoso.com\n"
        "• p=quarantine = put failing unaligned mail into Junk/Quarantine.\n"
        "• pct=100 = enforce on 100% of mail.\n"
        "• rua=... = send daily aggregate XML reports to this mailbox.",
        ("SPF", "DKIM", "CompAuth", "From vs Return-Path vs Reply-To"),
        ("v=dmarc1", "_dmarc", "quarantine", "reject", "5.7.515"),
    ),
    _d(
        "ARC",
        "Authenticated Received Chain",
        _MAIL_CAT,
        "Tab 5 (Email Headers)",
        "A chain of cryptographic headers stamped by legitimate email intermediaries (mailing lists, forwarding services, spam gateways) preserving the ORIGINAL SPF/DKIM/DMARC verdict before the forwarder altered headers or IP.",
        "When email is forwarded, the forwarder's IP breaks SPF and a mailing-list footer breaks DKIM. ARC lets downstream providers like Microsoft 365 verify whether the original message was authentic when it first entered the trusted chain.",
        "Authentication-Results header: arc=pass (i=1 spf=pass dkim=pass dmarc=pass)\n"
        "• Even if direct SPF fails on the final hop because of forwarding, arc=pass tells EOP not to falsely reject the message.",
        ("SPF", "DKIM", "DMARC", "CompAuth"),
        ("arc=pass", "arc=none", "forwarding"),
    ),
    _d(
        "CompAuth",
        "Composite Authentication (Microsoft 365)",
        _MAIL_CAT,
        "Tab 5 (Email Headers)",
        "Microsoft 365's final combined authentication verdict inside Authentication-Results, rolling SPF, DKIM, DMARC, ARC, and Exchange heuristics into one clear pass/fail decision.",
        "Values: 'pass' = passed authentication, 'softpass' = passed with implicit/fallback trust (e.g. older domain without DMARC), 'fail' = spoofed/failed authentication, 'none' = skipped/internal mail.",
        "Header: Authentication-Results: compauth=fail reason=001\n"
        "• 'compauth=fail' means Microsoft considers the sender domain unverified/spoofed — even if the display name looks like your CEO!",
        ("SPF", "DKIM", "DMARC", "ARC", "EOP"),
        ("composite auth", "compauth=pass", "compauth=fail"),
    ),
    _d(
        "SCL",
        "Spam Confidence Level",
        _MAIL_CAT,
        "Tab 5 (Email Headers 'SCL')",
        "A numeric score from -1 to 9 stamped by Microsoft 365 (inside X-Forefront-Antispam-Report) indicating how confident EOP is that a message is spam.",
        "Scale: -1 = bypassed spam filter (safe allowlist/internal mail), 0–1 = not spam (deliver to Inbox), 5–6 = spam (Junk or Quarantine depending on policy), 9 = high-confidence spam/phishing.",
        "Header: X-Forefront-Antispam-Report: ...;SCL:5;SFV:SPM;...\n"
        "• SCL:5 explains why the user says 'I never got it' — check their Junk Email folder or Quarantine!",
        ("EOP", "BCL", "SFV (NSPM/SPM/SKS/BLK)"),
        ("spam score", "scl:5", "scl:9", "-1"),
    ),
    _d(
        "BCL",
        "Bulk Complaint Level",
        _MAIL_CAT,
        "Tab 5 (Email Headers 'BCL')",
        "A score from 0 to 9 assigned by Microsoft 365 measuring how likely a commercial newsletter or marketing blast is to generate recipient spam complaints.",
        "0 = not bulk email (1-to-1 person email). 1–3 = reputable bulk sender (few complaints). 4–7 = borderline marketing blast (often filtered if tenant Bulk threshold is lowered, default 7). 8–9 = aggressive unwanted bulk sender.",
        "Header: X-Forefront-Antispam-Report: ...;SCL:1;BCL:6;SFV:NSPM;...\n"
        "• Even though SCL is low (not classic spam), a high BCL tells you the message was generated by a mass-marketing platform.",
        ("SCL", "EOP", "SFV (NSPM/SPM/SKS/BLK)"),
        ("bulk", "newsletter", "bcl"),
    ),
    _d(
        "SFV (NSPM/SPM/SKS/BLK)",
        "Spam Filtering Verdict",
        _MAIL_CAT,
        "Tab 5 (Email Headers 'SFV')",
        "Short verdict code inside Microsoft 365's X-Forefront-Antispam-Report explaining WHY EOP took its filtering decision (not spam, spam, skipped safe sender, blocked by tenant rule, etc.).",
        "Key codes: NSPM = Not Spam · SPM = Marked as Spam · SKS = Skipped (safe internal/connector/allowlist) · SKN = Skipped (no filtering) · SKB = Marked as Spam by Tenant Block List · BLK = Blocked by User/Admin Block List · SKA = Skipped (approved sender).",
        "Header: X-Forefront-Antispam-Report: CIP:203.0.113.10;CTRY:US;SCL:5;BCL:0;SFV:SPM\n"
        "• If a legitimate vendor gets SFV:SKB or SFV:BLK, stop looking at SPF/DNS — an admin/user block list or mail flow rule blocked it!",
        ("EOP", "SCL", "BCL", "CIP & CTRY"),
        ("sfv", "nspm", "spm", "sks", "skb", "blk", "ska"),
    ),
    _d(
        "CIP & CTRY",
        "Connecting IP Address & Country Code",
        _MAIL_CAT,
        "Tab 5 (Email Headers 'CIP'/'CTRY')",
        "Fields inside Microsoft 365's X-Forefront-Antispam-Report recording the exact public IP address (CIP) that handed the email to Exchange Online and the two-letter ISO country code (CTRY) geolocated for that IP.",
        "Tab 5 reads CIP automatically and enables the 'Check Sender / IP in Network Tab' button so you can run Reverse DNS (PTR) or Ping on it immediately. Unexpected countries (CTRY) for a local vendor invoice are a strong phishing signal.",
        "Header: CIP:203.0.113.10;CTRY:US;LANG:en;...\n"
        "• CIP = 203.0.113.10 (the external mail server IP).\n"
        "• CTRY = US (country).\n"
        "• LANG = detected message language.",
        ("SFV (NSPM/SPM/SKS/BLK)", "PTR (Reverse DNS)", "IPv4 & IPv6"),
        ("cip", "ctry", "lang", "originating ip"),
    ),
    _d(
        "From vs Return-Path vs Reply-To",
        "Email Header Identity Addresses",
        _MAIL_CAT,
        "Tab 5 (Spoofing Warnings)",
        "Three separate email addresses inside every message header: 'From' is what the user reads; 'Return-Path' (envelope sender / bounce address) is where NDRs go and what SPF checks; 'Reply-To' is where pressing Reply sends the answer.",
        "Legitimate bulk mailers occasionally differ on Return-Path (e.g. bounce.vendor.com), which is fine when aligned or DKIM-signed. Attackers exploit mismatches by putting your CEO in 'From:' while setting 'Reply-To:' to an attacker Gmail/Yahoo box.",
        "Header warning in Tab 5:\n"
        "  From: CEO <ceo@contoso.com>\n"
        "  Return-Path: <bounce@spoof.example>\n"
        "  Reply-To: attacker@evil.example\n"
        "• Both domain mismatches trigger amber Spoofing Alerts immediately!",
        ("SPF", "DMARC", "BEC"),
        ("spoofing", "return-path", "reply-to", "envelope"),
    ),
    _d(
        "SafeLinks & URL Defense",
        "Email Click-Time Link Protection Wrappers",
        _MAIL_CAT,
        "Tab 1 (URLs), Tab 3 (SafeLinks Unwrapper), Tab 7 (kql_urls)",
        "Security services (Microsoft Defender SafeLinks, Proofpoint URL Defense, Mimecast URL Protect) that rewrite URLs inside emails so they pass through a cloud scanner every time a user clicks them — blocking phishing sites even if they turned malicious after delivery.",
        "Because the wrapped link hides the real destination inside a percent-encoded query parameter ('?url=...'), analysts use Tab 3 to unwrap and defang it safely without accidentally opening the link in a browser!",
        "Wrapped: https://nam12.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.com%2Flogin&data=05\n"
        "• Unwrapped (Tab 3): https://example.com/login\n"
        "• Defanged for ticket note: hxxps://example[.]com/login",
        ("Defang & Refang", "IOC", "KQL"),
        ("safelinks", "proofpoint", "mimecast", "url defense"),
    ),
    _d(
        "Message Trace",
        "Exchange Online Mail Flow Audit Tool",
        _MAIL_CAT,
        "Tab 7 (exo_trace / exo_trace_recv), Tab 6 (NDR 5.1.1)",
        "Exchange Online's search log showing every email that passed through your tenant — whether Delivered, Quarantined, FilteredAsSpam, Pending, or Failed — along with timestamps, subject, and sender IP.",
        "Quick traces (< 10 days) return instantly in PowerShell via Get-MessageTrace. Historical searches (> 10 days, up to 90 days) require an asynchronous Historical Search report in Exchange Admin Center.",
        "Get-MessageTrace -RecipientAddress 'bob@contoso.com' -StartDate (Get-Date).AddDays(-2) -EndDate (Get-Date)\n"
        "• Status 'Delivered' means mail hit Bob's mailbox — check Junk, Focused/Other, and Inbox Rules next!",
        ("EXO", "EOP", "CIP & CTRY"),
        ("get-messagetrace", "mail flow", "quarantine"),
    ),
    _d(
        "Online Archive",
        "Exchange Online In-Place Archive Mailbox",
        _MAIL_CAT,
        "Tab 6 (NDR 5.2.2), Tab 7 (exo_mailbox)",
        "A secondary cloud-only mailbox attached to a user's primary mailbox that automatically stores older emails moved by retention policies — freeing up the primary 50 GB/100 GB mailbox without creating fragile local PST files.",
        "Because Online Archive lives purely in the cloud (never inside the PC's OST cache file), enabling it shrinks bloated Outlook OST files while keeping all old emails searchable.",
        "User hits NDR 5.2.2 (Mailbox Full at 49.8 GB).\n"
        "• Enable Online Archive + assign 'Default MRM Policy' (moves items > 2 years old to Archive automatically).",
        ("OST", "Recoverable Items & Litigation Hold", "EXO"),
        ("archive", "in-place archive", "mrm"),
    ),
    _d(
        "Recoverable Items & Litigation Hold",
        "Hidden Exchange Retention / Legal Hold Folder",
        _MAIL_CAT,
        "Tab 6 (NDR 5.2.2), Tab 7 (exo_stats)",
        "A hidden subfolder inside every Exchange mailbox storing deleted, purged, and versioned items. When Litigation Hold or a Purview Retention Policy is turned on, users can empty Deleted Items forever and Recoverable Items STILL keeps growing (up to 100 GB).",
        "Classic trap: a user swears they deleted 20 GB of emails, yet mailbox quota stays full! Always check 'TotalDeletedItemSize' in Get-EXOMailboxStatistics (Tab 7).",
        "Get-EXOMailboxStatistics output:\n"
        "  TotalItemSize: 12 GB | TotalDeletedItemSize: 98 GB\n"
        "• The mailbox is full because of Recoverable Items (hold), NOT Inbox — enable Auto-Expanding Archive!",
        ("Online Archive", "EXO", "NDR"),
        ("litigation hold", "recoverable items", "purview"),
    ),
    _d(
        "Mail Loop (Hop Count)",
        "SMTP Routing Loop (NDR 5.4.14)",
        _MAIL_CAT,
        "Tab 5 (Hop Timeline), Tab 6 (NDR 5.4.14)",
        "Condition where two mail servers keep forwarding the same message back and forth to each other until the message exceeds the maximum 'Received:' hop count limit and bounces with 5.4.14.",
        "Usually caused by a misconfigured Inbound/Outbound Connector, an Internal Relay accepted domain with no matching mailbox on-prem, or circular forwarding rules between two users.",
        "Paste raw headers into Tab 5 and look at the Hop Timeline:\n"
        "  Hop #1: mail1.contoso.com → exo.protection.outlook.com\n"
        "  Hop #2: exo.protection.outlook.com → mail1.contoso.com (repeats 15+ times!)",
        ("Authoritative vs Internal Relay", "NDR", "SMTP & ESMTPS"),
        ("hop count", "5.4.14", "routing loop"),
    ),
)
