"""Curated offline MSP/M365/Windows/Exchange/Event ID/HTTP error lookup catalog with learning guides."""

from __future__ import annotations

from dataclasses import dataclass

ERROR_CATALOG_CATEGORIES: tuple[str, ...] = (
    "All",
    "Entra / AADSTS",
    "Windows / Intune",
    "Exchange / SMTP",
    "Event ID",
    "HTTP",
)


@dataclass(frozen=True)
class ErrorCatalogEntry:
    """Single offline error or event code reference entry."""

    code: str
    category: str
    title: str
    meaning: str
    causes: tuple[str, ...]
    fixes: tuple[str, ...]
    tags: tuple[str, ...] = ()
    when_seen: str = ""
    example: str = ""


def _e(
    code: str,
    category: str,
    title: str,
    meaning: str,
    causes: tuple[str, ...],
    fixes: tuple[str, ...],
    tags: tuple[str, ...] = (),
    when_seen: str = "",
    example: str = "",
) -> ErrorCatalogEntry:
    return ErrorCatalogEntry(code, category, title, meaning, causes, fixes, tags, when_seen, example)


BUILTIN_ERROR_CATALOG: tuple[ErrorCatalogEntry, ...] = (
    # --- Entra / AADSTS ---
    _e("AADSTS50053", "Entra / AADSTS", "Smart Lockout / Account Locked", "User account is temporarily locked due to too many invalid sign-in attempts.", ("Password spray / brute force", "Cached stale password on mobile/VPN"), ("Check Entra Sign-In logs & Lockout status", "Confirm no stale creds on phone/Outlook/VPN"), ("lockout", "password", "entra"),
       "Appears in Entra ID Sign-In logs or the Microsoft 365 login screen right after repeated failed passwords or an external password spray.",
       "Log: 'AADSTS50053: The account is locked' from IP 185.x.x.x -> Check Sign-In logs for foreign attempts; if legitimate, wait out lockout or clear cached mobile/Outlook passwords."),
    _e("AADSTS50057", "Entra / AADSTS", "User Account Disabled", "The Entra ID user account is disabled.", ("Offboarded user", "Accidental disable in AD/Entra"), ("Verify accountEnabled in Entra ID or on-prem AD", "Re-enable only after manager approval"), ("disabled", "account"),
       "Shows on the M365 sign-in page or in Entra Sign-In logs when a terminated, paused, or accidentally disabled employee tries to sign in.",
       "Log: 'AADSTS50057: The user account is disabled' -> Run Get-MgUser (Tab 7) to check OnPremisesSyncEnabled before re-enabling (with approval)."),
    _e("AADSTS50058", "Entra / AADSTS", "Silent Sign-In Required", "No valid session cookie exists; interactive sign-in is required.", ("Expired refresh token", "Cleared browser cookies"), ("Prompt interactive sign-in", "Verify Conditional Access sign-in frequency"), ("token", "sso"),
       "Seen in browser SSO redirects, Teams embedded sign-in, or non-interactive Entra Sign-In logs after cookies/tokens expire.",
       "Normal in non-interactive logs when a user cleared Chrome cache; interactive sign-in usually resolves it immediately."),
    _e("AADSTS50074", "Entra / AADSTS", "Strong Authentication Required", "User did not satisfy MFA or strong auth prompt.", ("MFA prompt dismissed/timed out", "Legacy client cannot prompt MFA"), ("Retry sign-in and approve MFA prompt", "Check MFA methods and CA policy"), ("mfa",),
       "Common in Entra Sign-In logs when MFA was required by Conditional Access or Security Defaults and the user closed the prompt or used an older client.",
       "If seen repeatedly for a mailbox app, check if the app supports Modern Auth; otherwise replace or reconfigure it with OAuth."),
    _e("AADSTS50076", "Entra / AADSTS", "MFA Challenge Required", "Policy requires MFA because of risk, location, or new session.", ("New IP/country", "CA policy enforcing MFA"), ("Complete MFA challenge", "Review Authentication Methods in Entra"), ("mfa", "risk"),
       "Appears when a user logs in from home/travel, a new browser, or an unfamiliar IP triggering a Conditional Access MFA prompt.",
       "Example: Travelling user gets AADSTS50076 in non-interactive Outlook logs -> Confirm their registered MFA methods via Get-MgUserAuthenticationMethod."),
    _e("AADSTS50020", "Entra / AADSTS", "User Account Does Not Exist in Tenant", "User is not provisioned as a member or guest in the target tenant.", ("Wrong tenant URL", "Missing B2B guest invite"), ("Verify correct tenant/UPN", "Send B2B guest invitation if external"), ("guest", "tenant", "b2b"),
       "Very common when a user clicks a SharePoint/Teams link belonging to a partner company or signs into Microsoft 365 with a personal Outlook/Hotmail account.",
       "Error banner: 'Selected user account does not exist in tenant Contoso' -> Try InPrivate browser with the exact work UPN or ask host to invite them as B2B guest."),
    _e("AADSTS50126", "Entra / AADSTS", "Invalid Username or Password", "Credentials rejected by Entra ID or federated IdP.", ("Typo or expired password", "Password out of sync (PHS)"), ("Verify password / reset if needed", "Check Entra Connect PHS health"), ("password", "login"),
       "Classic bad-password error in Entra Sign-In logs, Outlook, or Teams right after a password change or typo.",
       "If user swears their password works on AD login but fails in M365, inspect Entra Connect Password Hash Sync (PHS) health."),
    _e("AADSTS50131", "Entra / AADSTS", "Conditional Access Device State Blocked", "Conditional Access blocked sign-in based on device compliance or state.", ("Unmanaged/non-compliant device", "Legacy auth blocked"), ("Check Intune compliance state", "Inspect CA policy evaluation in Sign-In logs"), ("conditional access", "ca"),
       "Seen in Entra Sign-In logs when a Conditional Access policy evaluates device state/compliance and fails the sign-in.",
       "Example: User opens Outlook on personal laptop -> Check CA tab in Sign-In log to verify whether compliant/Hybrid-Joined device is required."),
    _e("AADSTS50158", "Entra / AADSTS", "External Security Challenge Not Satisfied", "External MFA or security policy requirement was not met.", ("Duo/Okta/third-party MFA incomplete", "Terms of Use not accepted"), ("Complete external MFA challenge", "Review Terms of Use / CA grant controls"), ("mfa", "external"),
       "Common in tenants using Duo/Okta custom controls or Entra Terms of Use policies during interactive sign-in.",
       "Look under Conditional Access -> Grant Controls to see whether an external MFA provider or Terms of Use prompt is waiting for acceptance."),
    _e("AADSTS50173", "Entra / AADSTS", "Fresh Token Needed (Password Changed)", "Token invalidated after password change/reset or session revocation.", ("Recent password reset", "Revoked sessions"), ("Sign out and sign back in", "Clear cached credentials in Credential Manager"), ("token", "revoked"),
       "Shows in Outlook/Teams/PowerShell logs right after a helpdesk password reset or 'Revoke sessions' action during BEC remediation.",
       "Completely expected after a reset — have the user fully sign out, clear Credential Manager, and authenticate with the new password."),
    _e("AADSTS53000", "Entra / AADSTS", "Device Not Compliant", "CA requires a compliant Intune-managed device.", ("Outdated OS or missing BitLocker", "Device not enrolled"), ("Sync device in Company Portal", "Resolve compliance failure in Intune"), ("intune", "compliance"),
       "Displays right after MFA succeeds on a laptop or phone when Conditional Access requires an Intune-compliant device.",
       "Run Get-MgDeviceManagementManagedDevice (Tab 7) -> Often caused by BitLocker off, outdated iOS/Windows, or stale check-in."),
    _e("AADSTS53003", "Entra / AADSTS", "Access Blocked by Conditional Access", "Sign-in matched a Conditional Access block policy.", ("Geo-block / untrusted IP", "Risky sign-in or legacy protocol"), ("Open Sign-In log → Conditional Access tab", "Verify named locations and policy scope"), ("ca", "block", "geo"),
       "Most frequent Conditional Access error page ('You cannot access this right now'). Happens with travel geo-blocks, legacy apps, or excluded-group gaps.",
       "Log shows FailureReason='Blocked by Conditional Access' -> Open the specific Sign-In event -> Conditional Access tab -> check which policy says 'Failure'."),
    _e("AADSTS65001", "Entra / AADSTS", "Admin/User Consent Required", "Application lacks delegated permission consent for this user/tenant.", ("New enterprise app", "Admin consent workflow enabled"), ("Review requested Graph scopes", "Grant admin consent if app is approved"), ("oauth", "consent", "app"),
       "Appears when a user tries a new third-party SaaS app or PowerShell script requesting Microsoft Graph scopes before an admin approved it.",
       "Example: Connect-MgGraph -Scopes AuditLog.Read.All returns AADSTS65001 -> Review requested scopes and approve only least-privilege permissions."),
    _e("AADSTS65004", "Entra / AADSTS", "User Declined Consent", "User clicked Cancel/Decline on the OAuth consent prompt.", ("User cancelled sign-in", "Unexpected permissions prompt"), ("Confirm app legitimacy with user", "Retry sign-in and accept consent"), ("oauth", "consent"),
       "Logged when a user cancels the Microsoft permissions screen during first-time SSO login to an app.",
       "Verify the app URL is legitimate before advising the user to retry and click Accept."),
    _e("AADSTS700016", "Entra / AADSTS", "Application Not Found in Directory", "App ID / Client ID does not exist in the specified tenant.", ("Wrong tenant ID in script/app", "App deleted or not consented"), ("Verify App Registration ClientId & TenantId", "Provision service principal in tenant"), ("app", "clientid"),
       "Common when configuring SSO, automation scripts, Graph API backups, or multi-tenant apps with the wrong Tenant ID.",
       "Check whether the script accidentally used Tenant A's GUID with Tenant B's ClientId (resolve GUID via Tab 7)."),
    _e("AADSTS7000215", "Entra / AADSTS", "Invalid Client Secret", "Client secret value is wrong, expired, or secret ID was used instead of value.", ("Expired secret", "Pasted Secret ID instead of Value"), ("Generate new client secret and store Value", "Update app config / Key Vault"), ("secret", "oauth"),
       "Classic automation/backup failure the day an Entra App Registration client secret expires or when someone pastes the Secret ID GUID by mistake.",
       "Check App Registration -> Certificates & Secrets: compare Expiration date and remember Entra only shows the secret Value once at creation."),
    _e("AADSTS700082", "Entra / AADSTS", "Refresh Token Expired (Inactivity)", "Refresh token exceeded its inactivity lifetime.", ("Device/app unused > 90 days", "Revoked token"), ("Sign in interactively again", "Verify token lifetime policy"), ("token", "expired"),
       "Seen when an employee returns from extended leave or a background connector hasn't refreshed for over 90 days.",
       "An interactive sign-in immediately issues a fresh refresh token."),
    _e("AADSTS90002", "Entra / AADSTS", "Tenant Not Found", "Domain or tenant ID was not found in Entra ID.", ("Typo in domain/tenant GUID", "Tenant deleted"), ("Check tenant ID / verified domain spelling", "Confirm right Azure cloud (Global vs Gov)"), ("tenant",),
       "Appears in OAuth scripts, Graph API calls, or federation URLs when the tenant GUID or domain name has a typo.",
       "Example: calling login.microsoftonline.com/contso.com (typo) -> Verify exact verified domain or tenant GUID via Get-MgOrganization."),
    _e("AADSTS90008", "Entra / AADSTS", "User/Token Tenant Mismatch", "Token issued for a different tenant than the resource requested.", ("Multi-tenant cached browser session", "Wrong account selected"), ("Try Incognito/InPrivate window", "Sign out of conflicting accounts"), ("tenant", "session"),
       "Frequent for MSP techs logged into multiple customer tenants in the same browser profile.",
       "Open an InPrivate/Incognito window or dedicated browser profile for each client tenant."),
    # --- Windows / Intune / Update HRESULTs & NTSTATUS ---
    _e("0x80070005", "Windows / Intune", "E_ACCESSDENIED (Access Denied)", "Process or user lacks required NTFS, Registry, or admin permissions.", ("Missing elevation/admin rights", "ACL restriction or AV block"), ("Run as administrator / SYSTEM", "Check NTFS/Registry ACLs & EDR logs"), ("access denied", "permission"),
       "One of the most common Windows errors — appears in Intune Win32 installs, Windows Update, PowerShell scripts, DCOM/RPC, or file copies.",
       "Example: MSI install fails with 0x80070005 -> Check if installer runs as User instead of System context, or if EDR blocked a registry write."),
    _e("0x80070002", "Windows / Intune", "ERROR_FILE_NOT_FOUND", "Required file, payload, or path could not be found.", ("Missing installer file", "Broken Windows Update cache"), ("Verify file path & detection rule", "Reset SoftwareDistribution cache if WU"), ("missing", "file", "wu"),
       "Frequently seen in Windows Update, scheduled tasks, SCCM/Intune detection rules, or startup scripts referencing a missing binary.",
       "Example: Scheduled task returns Last Result 0x80070002 -> Check the exact exe/script path and quotes in Action settings."),
    _e("0x80070003", "Windows / Intune", "ERROR_PATH_NOT_FOUND", "Parent directory or network share path does not exist.", ("Typo in UNC/local path", "Unmounted drive"), ("Test-Path on target directory", "Check DFS/SMB share availability"), ("path", "share"),
       "Appears when a script, backup job, or installer targets a folder or UNC path that was renamed, moved, or unmapped.",
       "Verify parent folder exists locally or that SMB port 445 reaches the file server (Tab 4)."),
    _e("0x80070070", "Windows / Intune", "ERROR_DISK_FULL", "Insufficient free disk space to complete the operation.", ("Low C: drive space", "Large temp/CCM/WU cache"), ("Clean temp files & old profiles", "Free at least 10-20 GB for feature updates"), ("disk", "space"),
       "Shows during Windows feature upgrades, Outlook OST growth, SQL backups, or large Intune app deployments.",
       "Run Get-CimInstance Win32_LogicalDisk (Tab 7) -> FreeGB under 10 GB blocks cumulative/feature updates."),
    _e("0x8007052E", "Windows / Intune", "ERROR_LOGON_FAILURE", "Logon failure: unknown user name or bad password.", ("Wrong/cached credentials", "Expired service account password"), ("Check Credential Manager & locked status", "Verify username format (DOMAIN\\user or UPN)"), ("logon", "password"),
       "Appears on mapped network drives, scheduled tasks, SQL/IIS pools, or RDP prompts using incorrect or outdated credentials.",
       "Check whether the user recently changed their password while Credential Manager still holds the old one."),
    _e("0x800706BA", "Windows / Intune", "RPC Server Unavailable", "Remote RPC connection failed (often firewall or DNS issue).", ("Firewall blocking TCP 135 / dynamic ports", "Target offline or wrong DNS"), ("Test-NetConnection -Port 135", "Check DNS resolution & Remote Registry/RPC"), ("rpc", "firewall"),
       "Classic error during AD/GPO updates, remote WMI queries, Event Viewer remote connections, or printer management.",
       "First check DNS resolution and Ping (Tab 4) — stale DNS pointing to an offline IP causes 0x800706BA constantly."),
    _e("0x80072EE7", "Windows / Intune", "WININET_E_NAME_NOT_RESOLVED", "DNS name could not be resolved.", ("Broken DNS server or offline", "Proxy/VPN intercepting DNS"), ("Check ipconfig /all & nslookup", "Flush DNS (ipconfig /flushdns)"), ("dns", "network"),
       "Shows in Windows Update, Office activation, Company Portal, or WinINET apps whenever DNS lookup fails.",
       "Run DNS Lookup (Tab 4) on login.microsoftonline.com and check ipconfig /all DNS server entries."),
    _e("0x80072EFD", "Windows / Intune", "WININET_E_CANNOT_CONNECT", "Connection to server failed or was blocked.", ("Proxy/firewall blocking outbound 443", "TLS mismatch"), ("Test-NetConnection -Port 443", "Check WinHTTP proxy & firewall rules"), ("network", "proxy"),
       "Common on locked-down corporate networks, VPNs, or servers with stale WinHTTP proxy settings failing to reach Microsoft 365.",
       "Run netsh winhttp show proxy (Tab 7) and TCP Port 443 check (Tab 4)."),
    _e("0x80072F8F", "Windows / Intune", "SSL / Secure Channel Failure", "TLS handshake failed (often clock skew or outdated TLS/root CA).", ("System clock off > 5 min", "Missing root cert or TLS 1.0/1.1"), ("Sync system clock (w32tm /resync)", "Verify TLS 1.2 enabled & trusted roots"), ("tls", "ssl", "clock"),
       "Seen on fresh Windows installs with wrong BIOS clock, older Server 2012/2016 boxes lacking TLS 1.2, or SSL inspection proxies.",
       "Check w32tm /query /status (Tab 7) — a clock off by even 10 minutes breaks TLS cert validity!"),
    _e("0x80090016", "Windows / Intune", "NTE_BAD_KEYSET (TPM/Key Missing)", "TPM or cryptographic keyset could not be opened (common in Outlook/M365).", ("Corrupted BrokerPlugin/NGC folder", "TPM cleared/reset after BIOS update"), ("Clear AAD.BrokerPlugin cache", "Re-register device via dsregcmd if needed"), ("tpm", "outlook", "keyset"),
       "Very famous MSP error popup in Outlook/Teams/OneDrive right after a motherboard swap, BIOS update, or profile migration ('Trusted Platform Module malfunctioned').",
       "Rename the Microsoft.AAD.BrokerPlugin package folder in %LOCALAPPDATA%\\Packages and sign back into Work/School account."),
    _e("0x8009002D", "Windows / Intune", "NTE_INTERNAL_ERROR (TPM Failure)", "Internal TPM/crypto subsystem error during auth or BitLocker.", ("TPM firmware glitch", "Pending BIOS update"), ("Reboot & inspect tpm.msc", "Update BIOS/TPM firmware"), ("tpm", "hello"),
       "Appears during Windows Hello PIN setup, BitLocker checks, or M365 token renewal when the TPM chip hits an internal fault.",
       "Suspend BitLocker only if updating BIOS/TPM firmware, reboot, and verify TPM status in tpm.msc."),
    _e("0x80180014", "Windows / Intune", "MDM Enrollment Disabled / Blocked", "Device failed Intune MDM enrollment (policy or device limit).", ("Intune enrollment restriction blocking Windows personal", "Max device limit reached"), ("Check Enrollment Restrictions & device count", "Verify MDM scope & Intune license"), ("intune", "mdm", "enroll"),
       "Shows during Windows Autopilot/OOBE or when adding a Work/School account on a fresh laptop that isn't allowed to enroll personally.",
       "Confirm the user holds an Intune license AND check whether Enrollment Restrictions block personally owned Windows devices."),
    _e("0x8018000A", "Windows / Intune", "Device Already Enrolled", "Device is already enrolled with another MDM or stale record.", ("Stale MDM registry key", "Previous tenant enrollment"), ("Check dsregcmd /status & Settings > Access work", "Disconnect old MDM before re-enrolling"), ("intune", "mdm"),
       "Common on repurposed laptops previously enrolled in another tenant or after a partial Intune wipe/re-enrollment.",
       "Run dsregcmd /status (Tab 7) to check existing MDMUrl and AzureAdJoined values."),
    _e("0x8024001E", "Windows / Intune", "WU_E_SERVICE_STOP", "Windows Update operation stopped because the service shut down.", ("Update service restarted mid-install", "Pending reboot"), ("Reboot device and retry Windows Update", "Check wuauserv status"), ("wu", "update"),
       "Seen in WindowsUpdate.log or Intune Update Rings when a patch scan gets interrupted by a reboot or service restart.",
       "Check Get-Service wuauserv and reboot if pending before retrying."),
    _e("0x8024402F", "Windows / Intune", "WU_E_PT_ECP_SUCCEEDED_WITH_ERRORS / Network", "Windows Update could not reach Microsoft/WSUS endpoint.", ("Firewall/proxy blocking WU endpoints", "WSUS unreachable"), ("Verify outbound access to Windows Update", "Inspect WindowsUpdate.log"), ("wu", "wsus"),
       "Appears when clicking 'Check for updates' on a server or branch workstation behind a proxy or pointing at a retired WSUS server.",
       "Verify WinHTTP proxy (Tab 7) and TCP 443 connectivity to the configured WSUS or Microsoft endpoint."),
    _e("0x800F0922", "Windows / Intune", "CBS Update Rollback", "Cumulative update failed to commit and rolled back.", ("System Reserved partition full", ".NET Framework or VPN filter driver conflict"), ("Check CBS.log & System Reserved free space", "Temporarily disable VPN filter driver & retry"), ("wu", "rollback"),
       "Seen after a Windows Update reaches ~98% during reboot and prints 'We couldn't complete the updates. Undoing changes.'",
       "Inspect C:\\Windows\\Logs\\CBS\\CBS.log and check System Reserved partition free space (needs >= 15–30 MB free)."),
    _e("0x80040154", "Windows / Intune", "REGDB_E_CLASSNOTREG", "COM class is not registered.", ("32/64-bit mismatch", "Corrupted Office/app install"), ("Repair application (Office Quick/Online Repair)", "Verify architecture match"), ("com", "office"),
       "Common in Outlook add-ins, Excel macros, PowerShell COM calls, or Windows Settings apps after an incomplete update.",
       "Run Office Online Repair if seen in Outlook/Excel, or check whether a 32-bit vs 64-bit plugin mismatch exists."),
    _e("0xC0000064", "Windows / Intune", "STATUS_NO_SUCH_USER", "Username does not exist in AD/SAM.", ("Typo in username", "Deleted user"), ("Verify SamAccountName / UPN", "Check AD replication"), ("ntstatus", "4625"),
       "Appears as Status/SubStatus inside Windows Security Event 4625 on DCs or servers.",
       "Repeated 0xC0000064 entries for random names (admin1, test, root) usually indicate a bot/scanner probing usernames."),
    _e("0xC000006A", "Windows / Intune", "STATUS_WRONG_PASSWORD", "Username exists, but supplied password is incorrect.", ("Expired/changed password", "Cached credential mismatch"), ("Clear Credential Manager / test sign-in", "Check Event 4625 caller computer"), ("ntstatus", "4625", "password"),
       "The single most common SubStatus in Security Event 4625 — valid username, wrong password!",
       "Correlate Source IP & Workstation Name in Event 4625 to catch the stale mapped drive, scheduled task, or mobile device."),
    _e("0xC000006D", "Windows / Intune", "STATUS_LOGON_FAILURE", "Generic bad username or auth info (check SubStatus).", ("Wrong password or unknown user", "Clock skew / Kerberos issue"), ("Check Event 4625 SubStatus code", "Inspect Caller Process & Source IP"), ("ntstatus", "4625"),
       "Top-level Status field inside Windows Event 4625 — always look one line down at SubStatus for the real reason!",
       "Example: Status=0xC000006D + SubStatus=0xC000006A means specifically 'wrong password'."),
    _e("0xC0000072", "Windows / Intune", "STATUS_ACCOUNT_DISABLED", "Account is currently disabled in AD.", ("Disabled AD account", "Pending onboarding"), ("Confirm HR status before enabling", "Check ADUC Account tab"), ("ntstatus", "4625"),
       "Seen in Event 4625 when a disabled service account or offboarded user's cached device still attempts authentication.",
       "Verify whether the account should stay disabled — if it's a service account, locate the caller host first."),
    _e("0xC0000193", "Windows / Intune", "STATUS_ACCOUNT_EXPIRED", "User account expiration date has passed.", ("Contractor end date passed", "Forgotten renewal"), ("Check AccountExpirationDate in AD", "Extend only with approval"), ("ntstatus", "4625"),
       "Shows in Event 4625 for contractors, interns, or seasonal staff whose AD Account Expires date rolled past midnight.",
       "Run Get-ADUser (Tab 7) to read AccountExpirationDate and confirm renewal approval with HR/manager."),
    _e("0xC0000234", "Windows / Intune", "STATUS_ACCOUNT_LOCKED_OUT", "AD account is locked out.", ("Stale cached creds on device/phone", "Repeated bad passwords"), ("Check Event 4740 Caller Computer Name", "Unlock after clearing cached creds"), ("ntstatus", "4625", "lockout"),
       "Appears in Event 4625 SubStatus whenever an already locked AD account keeps attempting sign-ins.",
       "Check Event 4740 on the PDC Emulator (Tab 7) to find the exact CallerPC before unlocking."),
    # --- Exchange / SMTP NDRs ---
    _e("5.1.1", "Exchange / SMTP", "Recipient Mailbox Not Found (550)", "Target email address does not exist on the destination server.", ("Typo in address", "Deleted mailbox or missing proxyAddress"), ("Verify SMTP proxyAddresses & alias", "Check Message Trace in Exchange Admin Center"), ("ndr", "smtp", "550"),
       "In bounce-back NDR emails ('Undeliverable: ...') right after sending to a mistyped, deleted, or unaliased address.",
       "Bounce: '550 5.1.1 User unknown' -> Confirm spelling and ask recipient IT if an alias or mailbox exists."),
    _e("5.1.10", "Exchange / SMTP", "RESOLVER.ADR.RecipientNotFound", "Address not found by Exchange recipient lookup.", ("Unlicensed mailbox", "Sync mismatch between AD and EXO"), ("Check EXO mailbox status & Entra license", "Verify DirSync proxyAddresses"), ("ndr", "exo"),
       "Very common M365 bounce right after creating a new user or removing their license before converting to a Shared Mailbox.",
       "Check Get-MgUserLicenseDetail and Get-EXOMailbox (Tab 7) to confirm a mailbox object actually exists."),
    _e("5.2.2", "Exchange / SMTP", "Mailbox Full (550)", "Recipient mailbox exceeded its storage quota.", ("Large mailbox / no archive", "Recoverable Items full"), ("Check mailbox size & Litigation Hold", "Enable Online Archive / auto-expanding archive"), ("ndr", "quota", "550"),
       "Returned in NDR bounces when sending to a mailbox at 100% of its 50 GB or 100 GB storage limit.",
       "Run Get-EXOMailboxStatistics (Tab 7) — check both TotalItemSize AND TotalDeletedItemSize (Recoverable Items)."),
    _e("5.4.1", "Exchange / SMTP", "Recipient Address Rejected (Access Denied)", "DBEB rejected mail because recipient is unknown in accepted domain.", ("Missing mailbox in EXO on shared domain", "Cutover/hybrid routing issue"), ("Verify Accepted Domain type (Authoritative vs Internal Relay)", "Check mail-enabled object exists"), ("ndr", "dbeb"),
       "Seen in Exchange Online bounces during hybrid migrations or split-domain setups when Directory Based Edge Blocking rejects an address.",
       "Run Get-AcceptedDomain (Tab 7) — if mail belongs on an on-prem server, domain type may need InternalRelay."),
    _e("5.4.14", "Exchange / SMTP", "Hop Count Exceeded (Mail Loop)", "Message bounced between servers creating a routing loop.", ("Misconfigured EXO connector", "Bad MX or Internal Relay loop"), ("Inspect Received hops in header analyzer", "Check Inbound/Outbound connectors & MX"), ("ndr", "loop"),
       "Appears in NDRs when email ping-pongs endlessly between M365 and a spam gateway / on-prem Exchange server.",
       "Paste the raw headers into Tab 5 (Email Header Analyzer) to visually spot the two repeating hop servers!"),
    _e("5.7.1", "Exchange / SMTP", "Delivery Not Authorized / Rejected", "Policy, transport rule, block list, or relay restriction rejected mail.", ("Blocked sender/IP", "External sender posting to internal DL"), ("Inspect NDR details & transport rules", "Check DL 'require senders authenticated' setting"), ("ndr", "policy"),
       "Frequent bounce when an external vendor emails an internal-only Distribution List, or a Mail Flow rule blocks the message.",
       "Read the text right after '550 5.7.1' in the NDR — Exchange prints whether a transport rule, DL restriction, or IP block triggered it."),
    _e("5.7.13", "Exchange / SMTP", "Sender Disabled / Not Allowed to Send", "Sending account is disabled or blocked from sending.", ("User mailbox disabled", "Outbound spam block"), ("Check Restricted Entities in Defender", "Confirm user account enabled"), ("ndr", "spam"),
       "Seen when a user who triggered outbound spam limits tries sending mail and gets bounced immediately.",
       "Check Microsoft Defender -> Email & collaboration -> Review -> Restricted entities."),
    _e("5.7.23", "Exchange / SMTP", "SPF Validation Failed", "Destination rejected message because SPF check failed.", ("Missing sending IP/include in SPF", "Too many DNS lookups (>10)"), ("Query SPF record in Network tab", "Verify all authorized senders included"), ("ndr", "spf"),
       "Common when a CRM, ERP, website contact form, or ticketing tool sends email as your client's domain without being added to SPF.",
       "Run DNS -> SPF in Tab 4 and verify the sending service's 'include:' mechanism is inside the single v=spf1 record."),
    _e("5.7.51", "Exchange / SMTP", "Tenant Restricts External Auto-Forwarding", "Outbound spam policy blocks automatic forwarding to external domains.", ("Auto-forwarding disabled by default", "Inbox forwarding rule"), ("Verify legitimate business need", "Configure dedicated outbound spam policy exception"), ("ndr", "forward"),
       "Modern M365 tenants block external auto-forwarding by default to stop data exfiltration — users hit this bounce after adding a Gmail forward rule.",
       "Confirm manager approval before creating a scoped outbound spam policy allowing only that mailbox to forward."),
    _e("5.7.57", "Exchange / SMTP", "Client Not Authenticated to Send Mail", "SMTP AUTH disabled for tenant or mailbox.", ("SMTP AUTH turned off", "Security Defaults blocking basic auth"), ("Use Graph API / OAuth or High Volume Email", "If legacy relay needed, scope SMTP AUTH to single mailbox"), ("ndr", "smtp auth"),
       "Classic error from multifunction scan-to-email printers, copiers, or legacy ERP apps attempting basic SMTP AUTH on port 587.",
       "Prefer Direct Send / High Volume Email / OAuth over enabling SMTP AUTH tenant-wide."),
    _e("5.7.515", "Exchange / SMTP", "DMARC Authentication Required", "Receiver rejected message due to missing/failing SPF+DKIM+DMARC.", ("Missing DKIM CNAMEs or DMARC TXT", "Unaligned From domain"), ("Check DMARC & DKIM in Network tab", "Enable DKIM signing in Defender"), ("ndr", "dmarc"),
       "Increasingly common bounce when sending to Gmail, Yahoo, or Microsoft 365 without valid SPF/DKIM alignment and a DMARC record.",
       "Test the sender domain with Tab 4 DNS lookups: SPF, DMARC, and DKIM (selector1)."),
    _e("5.7.606", "Exchange / SMTP", "Sender IP Blocked (Spam/Reputation)", "Sending IP is on Microsoft's blocked sender list.", ("Compromised host sending spam", "Shared IP reputation"), ("Check IP blacklist & Defender alerts", "Submit delist request after remediation"), ("ndr", "ip"),
       "Seen when an external sender's static IP or a client's shared web-hosting server got flagged for sending spam to Microsoft 365.",
       "Sender IT must fix any compromised sender first, then request delisting at sender.office.com."),
    _e("5.7.708", "Exchange / SMTP", "Access Denied, Traffic Not Accepted from IP", "New/trial tenant IP or suspicious traffic blocked by EOP.", ("Unverified trial tenant", "Shared hosting IP"), ("Verify domain & contact Microsoft Support if trial", "Confirm SPF/DKIM configured"), ("ndr", "eop"),
       "Often hits brand-new M365 trial tenants or low-reputation cloud IPs trying to send outbound email through EOP.",
       "Verify domain ownership, SPF/DKIM, and open a Microsoft Support ticket if it's a legitimate new tenant."),
    _e("4.4.7", "Exchange / SMTP", "Message Delayed / Queue Expired", "Server repeatedly tried delivery without reaching destination.", ("Remote mail server down", "Bad MX record or firewall on port 25"), ("Check MX record & port 25 reachability", "Verify recipient mail host uptime"), ("ndr", "delay", "queue"),
       "Received ~24–48 hours after a message gets stuck in retry queues when the recipient's MX host is unreachable.",
       "Run DNS -> MX and TCP Port 25 check on the recipient's MX host in Tab 4."),
    _e("4.7.500", "Exchange / SMTP", "Temporarily Deferred (Rate Limit)", "Recipient temporarily throttled incoming mail from this IP.", ("Sudden bulk send volume", "New IP warm-up"), ("Wait for automatic retry", "Check sending rate / spam alerts"), ("ndr", "throttle"),
       "Seen in Message Trace / delivery logs during newsletters, mass invoices, or sudden outbound bursts.",
       "Transient 4.x.x code — servers automatically retry. Check for compromised bulk sending if unexpected."),
    # --- Windows Event IDs ---
    _e("4624", "Event ID", "Successful Logon (Security)", "An account was successfully logged on (check Logon Type: 2=Interactive, 3=Network, 7=Unlock, 10=RDP).", ("Normal user/service sign-in", "Lateral movement check"), ("Check Logon Type, Source IP & Account Name", "Correlate with 4672 for admin privileges"), ("security", "logon"),
       "Recorded in Windows Security log on every sign-in, RDP connection, SMB share access, or scheduled task logon.",
       "Logon Type 10 + unfamiliar external SourceIP = unexpected RDP login! Always check Account Name & Source Network Address."),
    _e("4625", "Event ID", "Failed Logon (Security)", "An account failed to log on (inspect Status/SubStatus e.g. 0xC000006A bad password).", ("Wrong password", "Password spray / stale creds"), ("Check SubStatus, Source IP & Workstation Name", "Correlate with 4740 if lockouts occur"), ("security", "logon", "fail"),
       "Logged in Windows Security log on every bad password, expired account, or brute-force attempt.",
       "Look up the SubStatus hex (e.g. 0xC000006A = wrong password, 0xC0000234 = locked out) right here in Tab 6."),
    _e("4648", "Event ID", "Logon Using Explicit Credentials", "A process attempted logon using explicit alternate credentials (RunAs, scheduled task, RDP).", ("Admin RunAs / service task", "Possible credential replay"), ("Verify Subject User vs Target User", "Confirm expected process/destination"), ("security", "runas"),
       "Seen when an admin uses 'Run as administrator' with separate credentials, RDP, or a script specifying alternate creds.",
       "Unexpected ProcessName (e.g. powershell.exe) targeting another server warrants security review."),
    _e("4672", "Event ID", "Special Privileges Assigned", "Administrative/special privileges assigned to a new logon.", ("Admin sign-in", "Escalated service account"), ("Verify expected admin account & host", "Audit unexpected interactive admin logons"), ("security", "admin"),
       "Paired immediately with Event 4624 whenever an administrator or SYSTEM account signs in.",
       "Auditing unexpected 4672 events helps confirm least-privilege compliance."),
    _e("4720", "Event ID", "User Account Created", "A new local or Active Directory user account was created.", ("Onboarding", "Unauthorized persistence"), ("Confirm ticket/HR authorization", "Check who created it (Subject field)"), ("security", "ad"),
       "Logged on DCs or local machines whenever a user account is added — great for auditing onboarding or catching rogue admin accounts.",
       "Match Subject Account Name against an approved onboarding ticket."),
    _e("4723", "Event ID", "Attempt to Change Account Password", "User attempted to change their own password.", ("Self-service password change", "Policy rejection if failed"), ("Verify status (Success vs Failure)", "Check password complexity policy"), ("security", "password"),
       "Recorded in Security log when a user presses Ctrl+Alt+Del -> Change a password or uses SSPR.",
       "Audit Failure indicates the new password violated complexity or history rules."),
    _e("4724", "Event ID", "Attempt to Reset Account Password", "Admin attempted to reset another user's password.", ("Helpdesk reset", "Unauthorized reset"), ("Match Subject admin with ticket record", "Check recent 4740/4625 events"), ("security", "password"),
       "Logged on DCs whenever a helpdesk tech or admin resets someone's AD password.",
       "Always verify Subject matches an authorized tech and open ticket during IR reviews."),
    _e("4740", "Event ID", "User Account Locked Out", "Logged on PDC Emulator when an AD account locks out.", ("Stale cached creds on device/phone", "Brute force"), ("Check Caller Computer Name field", "Clear cached creds before unlocking"), ("security", "lockout", "ad"),
       "THE gold-standard event for AD lockout troubleshooting — always check the PDC Emulator Security log!",
       "Caller Computer Name: 'LAPTOP-JANE' tells you exactly which machine holds the stale password."),
    _e("4768", "Event ID", "Kerberos TGT Requested", "Domain Controller received a Kerberos Ticket Granting Ticket request.", ("Normal AD sign-in", "Pre-auth/clock skew failure"), ("Check Result Code (0x0 OK, 0x18 bad pwd, 0x25 clock skew)", "Verify NTP sync if 0x25"), ("kerberos", "ad"),
       "Logged on DCs when a Windows client requests its initial Kerberos ticket at logon or unlock.",
       "Result Code 0x25 means clock skew > 5 min — check w32tm /query /status (Tab 7)!"),
    _e("4769", "Event ID", "Kerberos Service Ticket Requested", "DC issued (or denied) a TGS for a service/SPN.", ("Normal resource access", "Kerberoasting audit (RC4 0x17)"), ("Check Ticket Encryption Type & Service Name", "Prefer AES-256 (0x12) over RC4"), ("kerberos", "ad"),
       "Recorded on DCs whenever a user accesses a file share, SQL server, or SPN-backed app over Kerberos.",
       "High volume of Encryption Type 0x17 (RC4) across service accounts is a classic Kerberoasting indicator."),
    _e("4771", "Event ID", "Kerberos Pre-Authentication Failed", "Kerberos pre-auth failed (usually bad password or clock skew).", ("Wrong password", "Clock skew > 5 min"), ("Check Failure Code (0x18 bad pwd, 0x25 clock skew)", "Check Client Address"), ("kerberos", "password"),
       "Often appears right alongside AD lockouts when a domain PC sends a stale password during Kerberos pre-authentication.",
       "Failure Code 0x18 = bad password; 0x25 = clock skew; Client Address shows the exact IP."),
    _e("4776", "Event ID", "NTLM Credential Validation", "DC attempted to validate NTLM credentials.", ("Legacy app / SMB / mapped drive", "Stale password"), ("Check Error Code (0xC000006A bad pwd) & Source Workstation", "Migrate away from NTLM where possible"), ("ntlm", "ad"),
       "Seen when legacy apps, printers, VPN gateways, or IP-based SMB paths authenticate via NTLM instead of Kerberos.",
       "Use Source Workstation to hunt down old scripts or mobile apps triggering lockouts via NTLM."),
    _e("41", "Event ID", "Kernel-Power Critical Reboot", "System rebooted without cleanly shutting down first.", ("Power loss", "BSOD / hard freeze / PSU fault"), ("Check Event 6008 & minidump / BugCheck 1001", "Inspect hardware/drivers/thermals"), ("system", "crash", "bsod"),
       "Critical red entry in Windows System log after a power outage, hard power-button hold, or Blue Screen crash.",
       "If BugcheckCode is non-zero in XML details, convert it and correlate with Event 1001 for the faulting driver."),
    _e("1000", "Event ID", "Application Error / Crash", "An application crashed due to a faulting module or exception.", ("Buggy add-in / driver", "Corrupted DLL or update"), ("Note Faulting Application & Module name", "Check exception code (e.g. 0xc0000005)"), ("application", "crash"),
       "Found in Windows Application log right when Outlook, Teams, Explorer, or an LOB app closes unexpectedly.",
       "Check Faulting module path — e.g. a third-party print driver or COM add-in DLL."),
    _e("1001", "Event ID", "WER / BugCheck Crash Report", "Windows Error Reporting recorded a BSOD stop code or app crash.", ("Driver crash", "Memory/hardware issue"), ("Read stop code & analyze C:\\Windows\\Minidump", "Update chipset/GPU/NIC drivers"), ("bsod", "crash"),
       "Paired with Event 41 after a Windows Blue Screen reboot — includes the exact BugCheck stop code and dump path.",
       "Example: '0x0000009f DRIVER_POWER_STATE_FAILURE' points to sleep/power/NIC/GPU drivers."),
    _e("1014", "Event ID", "DNS Client Name Resolution Timeout", "DNS query timed out waiting for configured DNS server.", ("DNS server unreachable", "Wi-Fi drop / VPN split-DNS"), ("Check DNS server list & Event timing", "Run DNS lookup test in Network tab"), ("dns", "network"),
       "Warning in System log (DNS Client Events) when a workstation gets no answer from its primary DNS server.",
       "Frequent 1014 warnings during Teams drops point to flaky Wi-Fi, bad VPN DNS, or overloaded firewall DNS forwarder."),
    _e("1058", "Event ID", "Group Policy Processing Failed (SYSVOL)", "Client could not read gpt.ini from SYSVOL on the DC.", ("DNS/SMB/DFSR issue", "Network connectivity drop"), ("Check nltest /dsgetdc & SMB port 445", "Run gpupdate /force after fixing DC reachability"), ("gpo", "ad"),
       "Appears in System log when gpupdate fails to download a GPO file from \\\\domain\\SYSVOL.",
       "Run TCP Port 445 check against the DC in Tab 4 and verify dcdiag /q on the DC."),
    _e("1129", "Event ID", "Group Policy Failed (No DC Connectivity)", "Client could not contact a domain controller to process GPO.", ("Off-VPN laptop", "Slow link / DNS error"), ("Connect VPN / verify DC DNS SRV records", "Check Network tab DNS lookup"), ("gpo", "vpn"),
       "Very normal on remote domain-joined laptops before VPN connects — alarming only on in-office wired desktops.",
       "If seen in the office, check whether the NIC has a public DNS server configured instead of the internal DC."),
    _e("6008", "Event ID", "Unexpected Previous Shutdown", "Previous Windows shutdown was unexpected.", ("BSOD / power outage / hard reset", "Hung shutdown"), ("Correlate with Event 41 & 1001", "Verify UPS/power & driver health"), ("system", "reboot"),
       "Logged at boot in Windows System log alongside Event 41 — tells you the exact last timestamp the OS was alive before crashing.",
       "Message: 'The previous system shutdown at 2:17:44 AM was unexpected.' -> Check UPS logs or scheduled tasks around 2:17 AM."),
    _e("7034", "Event ID", "Service Terminated Unexpectedly", "A Windows service crashed unexpectedly.", ("App bug / dependency crash", "Memory exhaustion"), ("Check Application log around same timestamp", "Review service recovery options"), ("service", "crash"),
       "Red System log error when Print Spooler, SQL Server, Backup Agent, or AV crashes without restarting cleanly.",
       "Always check the Application log at the same second for a matching Event 1000 faulting module."),
    _e("7036", "Event ID", "Service Entered Running/Stopped State", "Informational service state transition log.", ("Normal start/stop", "Rapid crash/restart loop"), ("Look for frequent repeated transitions", "Correlate with 7034/7031"), ("service",),
       "Informational noise most of the time — useful when spotting a service flipping Running <-> Stopped every few seconds.",
       "Example: Print Spooler logging 7036 stopped/running 20x in a minute signals a poisoned print job or bad driver."),
    # --- HTTP Status Codes ---
    _e("400", "HTTP", "Bad Request", "Server could not understand the request due to malformed syntax.", ("Invalid JSON / query param", "Corrupted cookie/header"), ("Check payload/URL encoding", "Clear browser site cookies"), ("http", "api"),
       "Seen in browser DevTools, PowerShell Invoke-RestMethod, Graph API calls, or oversized SSO cookies.",
       "If a single user gets HTTP 400 only on Outlook Web / SharePoint, clearing site cookies fixes bloated header tokens."),
    _e("401", "HTTP", "Unauthorized", "Authentication required or bearer token invalid/expired.", ("Expired JWT / API key", "Missing Authorization header"), ("Inspect JWT expiry in Decoders tab", "Re-authenticate or refresh token"), ("http", "auth"),
       "Returned by Graph API, REST webhooks, or web portals when credentials/bearer tokens are missing or expired.",
       "Copy the Bearer JWT into Tab 3 (Decoders & Token Inspector) to check EXPIRED status and scopes!"),
    _e("403", "HTTP", "Forbidden", "Authenticated, but lacks permission/RBAC or blocked by WAF/CA.", ("Missing Graph scope / RBAC role", "Conditional Access / WAF block"), ("Verify required API permissions & roles", "Check IP restrictions / CA logs"), ("http", "rbac"),
       "Identity succeeded, but authorization denied access — classic missing Graph scope, SharePoint permission, or Cloudflare/WAF rule.",
       "Compare the JWT 'scp' / 'roles' claims (Tab 3) against the API endpoint's required permissions."),
    _e("404", "HTTP", "Not Found", "Requested resource or endpoint does not exist.", ("Wrong URL path or deleted object", "Wrong API version"), ("Double-check resource ID & URL", "Verify object exists in tenant"), ("http",),
       "Appears when opening deleted SharePoint files, mistyped URLs, or scripts referencing an outdated Graph endpoint or GUID.",
       "Verify whether the object exists in Trash/Recycle Bin or whether the tenant GUID changed."),
    _e("408", "HTTP", "Request Timeout", "Server timed out waiting for the client request.", ("Slow/unstable connection", "Large upload stall"), ("Retry request", "Check packet loss via Ping in Network tab"), ("http", "timeout"),
       "Seen on shaky Wi-Fi, VPN packet loss, or large uploads stalling before completion.",
       "Run Ping (4x) in Tab 4 to look for packet loss or high RTT jitter."),
    _e("429", "HTTP", "Too Many Requests (Throttled)", "Rate limit exceeded (Graph / EXO / API throttling).", ("Aggressive polling/script loop", "Shared tenant quota"), ("Respect Retry-After header", "Add exponential backoff / reduce concurrency"), ("http", "throttle", "graph"),
       "Common in large PowerShell migrations, Graph API sync tools, or busy shared-IP offices hitting Microsoft throttling.",
       "Read the Retry-After response header (seconds) and pause/backoff instead of hammering retries immediately."),
    _e("500", "HTTP", "Internal Server Error", "Unhandled error on the target server.", ("Backend bug / crash", "Service outage"), ("Check Service Health Dashboard", "Capture Request-ID / Timestamp for escalation"), ("http", "server"),
       "Server-side failure — usually not fixable on the user's laptop alone.",
       "Grab the exact UTC timestamp (Tab 2) and Correlation/Request-ID before escalating to vendor/Microsoft."),
    _e("502", "HTTP", "Bad Gateway", "Reverse proxy/gateway received an invalid response from upstream.", ("Upstream app down", "Misconfigured WAF/proxy"), ("Check backend service health & logs", "Retry after a short delay"), ("http", "gateway"),
       "Seen behind IIS ARR, Nginx, Cloudflare, Azure App Gateway, or VPN portals when the backend app crashed or restarted.",
       "Check whether the backend Windows service/app pool is running before touching client settings."),
    _e("503", "HTTP", "Service Unavailable", "Service temporarily overloaded or under maintenance.", ("Microsoft/vendor outage", "App pool stopped"), ("Check M365 Service Health / status page", "Retry with backoff"), ("http", "outage"),
       "Indicates planned maintenance, IIS App Pool stopped, or an active cloud vendor outage.",
       "Always check M365 Service Health Dashboard when multiple tenants report 503 simultaneously."),
    _e("504", "HTTP", "Gateway Timeout", "Proxy/gateway timed out waiting for upstream response.", ("Slow SQL/backend query", "Firewall dropping reply"), ("Check upstream latency & timeouts", "Verify network path"), ("http", "timeout"),
       "Occurs when an app gateway forwards a request that takes longer than its timeout (often 30–60s) to answer.",
       "Check backend CPU/SQL locks and firewall session timeouts between gateway and upstream server."),
)


def _is_fr(language: str) -> bool:
    return str(language or "en").strip().lower().startswith("fr")


def _normalize_code_query(q: str) -> str:
    return (q or "").strip().lower().removeprefix("event id ").removeprefix("event #").strip()


def search_error_catalog(
    query: str = "",
    category: str = "All",
) -> list[ErrorCatalogEntry]:
    """Search the offline error catalog, prioritizing exact and prefix code matches."""
    cat = (category or "All").strip()
    q_raw = (query or "").strip().lower()
    q_norm = _normalize_code_query(q_raw)

    pool = [
        entry
        for entry in BUILTIN_ERROR_CATALOG
        if cat == "All" or entry.category == cat
    ]
    if not q_raw:
        return pool

    exact: list[ErrorCatalogEntry] = []
    prefix: list[ErrorCatalogEntry] = []
    partial: list[ErrorCatalogEntry] = []
    for entry in pool:
        code_l = entry.code.lower()
        if code_l == q_raw or code_l == q_norm:
            exact.append(entry)
        elif code_l.startswith(q_raw) or (q_norm and code_l.startswith(q_norm)):
            prefix.append(entry)
        else:
            haystack = " ".join(
                (
                    entry.code,
                    entry.category,
                    entry.title,
                    entry.meaning,
                    entry.when_seen,
                    entry.example,
                    " ".join(entry.causes),
                    " ".join(entry.fixes),
                    " ".join(entry.tags),
                )
            ).lower()
            if q_raw in haystack or (q_norm and q_norm in haystack):
                partial.append(entry)
    return exact + prefix + partial


def format_error_entry_note(entry: ErrorCatalogEntry, *, language: str = "en") -> str:
    """Format an ErrorCatalogEntry for one-click Copy or Insert into Note."""
    fr = _is_fr(language)
    lines = [
        f"[{entry.code} — {entry.title}] ({entry.category})",
        f"{'Signification' if fr else 'Meaning'}: {entry.meaning}",
    ]
    if entry.causes:
        lines.append(f"{'Causes fréquentes' if fr else 'Likely Causes'}:")
        lines.extend(f"- {c}" for c in entry.causes)
    if entry.fixes:
        lines.append(f"{'Actions recommandées' if fr else 'Recommended Checks / Fixes'}:")
        lines.extend(f"- {f}" for f in entry.fixes)
    return "\n".join(lines)


def format_error_learning_guide(entry: ErrorCatalogEntry, *, language: str = "en") -> str:
    """Format the per-error 'When You'll See This & Real-World Example' learning box text."""
    fr = _is_fr(language)
    when_lbl = "Quand et où vous verrez ce code :" if fr else "When & Where You'll See This:"
    ex_lbl = "Exemple concret et démarche :" if fr else "Real-World Example & Triage Walkthrough:"
    when_text = (entry.when_seen or "").strip() or entry.meaning
    ex_text = (entry.example or "").strip() or (
        "; ".join(entry.fixes) if entry.fixes else entry.meaning
    )
    return f"{when_lbl}\n{when_text}\n\n{ex_lbl}\n{ex_text}"
