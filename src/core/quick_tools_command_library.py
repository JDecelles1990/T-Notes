"""Curated strictly read-only MSP/M365/AD/Windows/Network/KQL command library + learning guides + custom persistence."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Iterable, Sequence
import uuid

QUICK_TOOLS_CUSTOM_COMMANDS_KEY = "quick_tools_custom_commands"

COMMAND_CATEGORIES: tuple[str, ...] = (
    "All",
    "Entra / M365",
    "Exchange Online",
    "Active Directory",
    "Intune / Endpoint",
    "Windows Local & Events",
    "Network & DNS",
    "Defender KQL",
    "Custom",
)

COMMAND_SHELLS: tuple[str, ...] = ("All", "PowerShell", "CMD", "KQL")


@dataclass(frozen=True)
class CommandTemplate:
    """Single read-only copy/insert command template with learning guidance and optional placeholders."""

    id: str
    title: str
    category: str
    shell: str
    template: str
    description: str
    is_custom: bool = False
    when_to_use: str = ""
    example: str = ""


def _c(
    cid: str,
    title: str,
    cat: str,
    shell: str,
    tpl: str,
    desc: str,
    when_to_use: str,
    example: str,
) -> CommandTemplate:
    return CommandTemplate(
        id=cid,
        title=title,
        category=cat,
        shell=shell,
        template=tpl,
        description=desc,
        is_custom=False,
        when_to_use=when_to_use,
        example=example,
    )


BUILTIN_READONLY_COMMANDS: tuple[CommandTemplate, ...] = (
    # --- Entra / M365 (10) ---
    _c("entra_user", "Get Entra User Profile", "Entra / M365", "PowerShell",
       "Get-MgUser -UserId '{UPN}' -Property Id,DisplayName,UserPrincipalName,AccountEnabled,Department,JobTitle,OnPremisesSyncEnabled,LastPasswordChangeDateTime | Format-List",
       "Inspect core Entra ID user attributes and sync status.",
       "First check on any M365 sign-in, onboarding, or offboarding ticket. Confirms whether the account is enabled, cloud-only vs AD-synced (OnPremisesSyncEnabled), and when the password last changed.",
       "Get-MgUser -UserId 'alice@contoso.com' -Property Id,AccountEnabled,OnPremisesSyncEnabled | Format-List\n-> AccountEnabled: True | OnPremisesSyncEnabled: True (must edit in on-prem AD)."),
    _c("entra_user_guid", "Get Entra User by Object ID", "Entra / M365", "PowerShell",
       "Get-MgUser -UserId '{GUID}' -Property Id,DisplayName,UserPrincipalName,AccountEnabled,UserType | Format-List",
       "Resolve an Entra user directly from Object ID GUID.",
       "Use when an audit log, Conditional Access report, or Defender alert gives you only a user GUID instead of an email/UPN.",
       "Get-MgUser -UserId '40000000-0000-4000-8000-000000000001' -Property UserPrincipalName,UserType | Format-List\n-> Reveals whether it is a Member or Guest account and its current UPN."),
    _c("entra_licenses", "Get User License Details", "Entra / M365", "PowerShell",
       "Get-MgUserLicenseDetail -UserId '{UPN}' | Select-Object SkuPartNumber,SkuId,ServicePlans",
       "List assigned Microsoft 365 SKUs and service plans.",
       "Run when a user cannot open Outlook/Teams/OneDrive, gets 'no mailbox', or hits missing Defender/Intune features. Check ServicePlans for disabled sub-plans.",
       "Get-MgUserLicenseDetail -UserId 'bob@contoso.com' | Select-Object SkuPartNumber\n-> SPE_E3, TEAMS_EXPLORATORY (confirm EXCHANGE_S_ENTERPRISE is provisioned)."),
    _c("entra_mfa", "List User MFA Auth Methods", "Entra / M365", "PowerShell",
       "Get-MgUserAuthenticationMethod -UserId '{UPN}' | Select-Object Id,@{N='Type';E={$_.AdditionalProperties.'@odata.type'}}",
       "Enumerate registered MFA methods for a user.",
       "Use for MFA reset tickets, lost-phone calls, or Conditional Access loops to see what methods exist (Authenticator, FIDO2, SMS, TAP) before making changes.",
       "Get-MgUserAuthenticationMethod -UserId 'alice@contoso.com'\n-> Lists microsoftAuthenticatorAuthenticationMethod & phoneAuthenticationMethod entries."),
    _c("entra_signins", "Recent User Sign-Ins (Top 25)", "Entra / M365", "PowerShell",
       "Get-MgAuditLogSignIn -Filter \"userPrincipalName eq '{UPN}'\" -Top 25 | Select-Object CreatedDateTime,AppDisplayName,IpAddress,ConditionalAccessStatus,@{N='Error';E={$_.Status.ErrorCode}},@{N='Reason';E={$_.Status.FailureReason}}",
       "Review recent interactive sign-ins, errors, and CA outcomes.",
       "Go-to command for login failures, MFA prompts, smart lockout, or suspected account compromise. Look for unfamiliar IpAddress/locations and non-zero Error codes.",
       "Get-MgAuditLogSignIn -Filter \"userPrincipalName eq 'alice@contoso.com'\" -Top 10\n-> Error 53003 + ConditionalAccessStatus 'failure' points straight to a CA block."),
    _c("entra_groups", "Get User Group Memberships", "Entra / M365", "PowerShell",
       "Get-MgUserMemberOf -UserId '{UPN}' -All | Select-Object Id,@{N='Name';E={$_.AdditionalProperties.displayName}},@{N='Type';E={$_.AdditionalProperties.'@odata.type'}}",
       "List all Entra groups and roles the user belongs to.",
       "Check when a user lacks access to SharePoint, apps, group-based licensing, or Conditional Access exclusions, or when auditing admin role assignments.",
       "Get-MgUserMemberOf -UserId 'alice@contoso.com' -All\n-> Confirms presence in 'SG-M365-BusinessPremium' or 'CA-Exclude-VPN'."),
    _c("entra_devices", "List User Registered Devices", "Entra / M365", "PowerShell",
       "Get-MgUserRegisteredDevice -UserId '{UPN}' | Select-Object Id,@{N='Name';E={$_.AdditionalProperties.displayName}},@{N='OS';E={$_.AdditionalProperties.operatingSystem}}",
       "Enumerate devices registered to the user in Entra ID.",
       "Helpful when troubleshooting device-based Conditional Access blocks, duplicate Autopilot/Entra records, or offboarding personal mobile devices.",
       "Get-MgUserRegisteredDevice -UserId 'alice@contoso.com'\n-> Lists 'LAPTOP-MTL-04 (Windows)' and 'iPhone (iOS)' registered under the user."),
    _c("entra_ca_policies", "List Conditional Access Policies", "Entra / M365", "PowerShell",
       "Get-MgIdentityConditionalAccessPolicy | Select-Object DisplayName,State,Id | Sort-Object DisplayName",
       "List all Conditional Access policies and their enabled/report-only state.",
       "Run during security posture reviews or when a sudden tenant-wide sign-in block happens after a policy change. Verify State (enabled vs enabledForReportingButNotEnforced).",
       "Get-MgIdentityConditionalAccessPolicy | Select-Object DisplayName,State\n-> Quickly spots 'Block Legacy Auth — enabled' or newly flipped MFA policies."),
    _c("entra_org", "Get Tenant Organization Summary", "Entra / M365", "PowerShell",
       "Get-MgOrganization | Select-Object Id,DisplayName,VerifiedDomains",
       "Display tenant ID and verified domains.",
       "Quick sanity check right after Connect-MgGraph to confirm you are connected to the correct customer tenant before running diagnostics.",
       "Get-MgOrganization | Select-Object Id,DisplayName\n-> Verify DisplayName matches the ticket's company before reading sensitive logs."),
    _c("entra_risky", "List Risky Users", "Entra / M365", "PowerShell",
       "Get-MgRiskyUser -Top 25 | Select-Object UserPrincipalName,RiskLevel,RiskState,RiskLastUpdatedDateTime",
       "Inspect Identity Protection risky user state.",
       "Use during phishing triage, impossible-travel alerts, or morning SOC checks to identify accounts flagged 'atRisk' or 'compromised'.",
       "Get-MgRiskyUser -Top 10\n-> Any user with RiskState='atRisk' and RiskLevel='high' needs immediate sign-in review."),

    # --- Exchange Online (10) ---
    _c("exo_mailbox", "Get Mailbox Summary", "Exchange Online", "PowerShell",
       "Get-EXOMailbox -Identity '{UPN}' -Properties ProhibitSendQuota,ArchiveStatus,ForwardingSmtpAddress,DeliverToMailboxAndForward | Format-List DisplayName,PrimarySmtpAddress,RecipientTypeDetails,ArchiveStatus,ForwardingSmtpAddress,DeliverToMailboxAndForward",
       "Check mailbox type, archive status, and forwarding settings.",
       "Essential when investigating missing incoming mail, full mailbox errors (5.2.2), shared vs user mailbox confusion, or hidden SMTP-level forwarding.",
       "Get-EXOMailbox -Identity 'alice@contoso.com' -Properties ArchiveStatus,ForwardingSmtpAddress\n-> ForwardingSmtpAddress set to an external Gmail address is a major BEC red flag."),
    _c("exo_stats", "Get Mailbox Size & Item Count", "Exchange Online", "PowerShell",
       "Get-EXOMailboxStatistics -Identity '{UPN}' | Select-Object DisplayName,TotalItemSize,ItemCount,TotalDeletedItemSize,LastLogonTime",
       "Inspect mailbox quota usage and recoverable items size.",
       "Run on 'mailbox full' (NDR 5.2.2) or slow Outlook tickets. Check TotalDeletedItemSize too — Litigation Hold can fill Recoverable Items even if Inbox looks empty.",
       "Get-EXOMailboxStatistics -Identity 'finance@contoso.com'\n-> TotalItemSize: 49.4 GB (near 50 GB quota) -> recommend Online Archive."),
    _c("exo_rules", "Check Inbox Rules (Forwarding/Delete)", "Exchange Online", "PowerShell",
       "Get-InboxRule -Mailbox '{UPN}' | Select-Object Name,Enabled,ForwardTo,ForwardAsAttachmentTo,RedirectTo,DeleteMessage,MoveToFolder",
       "Hunt for suspicious inbox forwarding or hide/delete rules.",
       "Mandatory check on every suspected phishing/BEC ticket! Attackers commonly add rules named '.' or 'RSS' to hide replies in RSS Feeds or redirect invoices externally.",
       "Get-InboxRule -Mailbox 'ceo@contoso.com'\n-> Red flag: Rule '1' with Enabled=True, DeleteMessage=True, MoveToFolder='RSS Feeds'."),
    _c("exo_perms", "Get Mailbox Permissions (FullAccess)", "Exchange Online", "PowerShell",
       "Get-EXOMailboxPermission -Identity '{UPN}' | Where-Object { $_.User -notlike 'NT AUTHORITY*' -and !$_.IsInherited }",
       "List delegated FullAccess permissions on a mailbox.",
       "Use when a user says 'I lost access to a shared mailbox' or during offboarding audits to confirm who can still open the mailbox.",
       "Get-EXOMailboxPermission -Identity 'ap@contoso.com' | Where-Object { !$_.IsInherited }\n-> Shows explicit FullAccess trustees like 'jane@contoso.com'."),
    _c("exo_sendas", "Get SendAs & SendOnBehalf", "Exchange Online", "PowerShell",
       "Get-EXORecipientPermission -Identity '{UPN}' | Where-Object { $_.Trustee -ne 'NT AUTHORITY\\SELF' }",
       "List explicit SendAs trustees on a mailbox.",
       "Run when a delegate gets 'You do not have permission to send this message on behalf of / as' when replying from a shared or executive mailbox.",
       "Get-EXORecipientPermission -Identity 'sales@contoso.com'\n-> Verify Trustee lists the user's UPN with AccessRights 'SendAs'."),
    _c("exo_trace", "Message Trace (Last 48h)", "Exchange Online", "PowerShell",
       "Get-MessageTrace -SenderAddress '{UPN}' -StartDate (Get-Date).AddDays(-2) -EndDate (Get-Date) | Select-Object Received,SenderAddress,RecipientAddress,Subject,Status",
       "Trace recent messages sent by a user over the last 48 hours.",
       "Use when a client reports recipients didn't get their email, or to confirm whether a compromised account sent outbound spam bursts.",
       "Get-MessageTrace -SenderAddress 'alice@contoso.com' -StartDate (Get-Date).AddDays(-2) -EndDate (Get-Date)\n-> Status 'Failed' or 'Quarantined' shows where delivery stopped."),
    _c("exo_trace_recv", "Message Trace (Received 48h)", "Exchange Online", "PowerShell",
       "Get-MessageTrace -RecipientAddress '{UPN}' -StartDate (Get-Date).AddDays(-2) -EndDate (Get-Date) | Select-Object Received,SenderAddress,Subject,Status,FromIP",
       "Trace recent messages delivered or blocked for a recipient.",
       "Best first step for 'I am waiting for an email that never arrived'. Distinguishes Delivered (check Junk/Inbox rules) vs Quarantined vs never reached Microsoft.",
       "Get-MessageTrace -RecipientAddress 'bob@contoso.com' -StartDate (Get-Date).AddDays(-1) -EndDate (Get-Date)\n-> Grab FromIP and run PTR/DNS lookup in Tab 4 if needed."),
    _c("exo_shared", "List Shared Mailboxes", "Exchange Online", "PowerShell",
       "Get-EXOMailbox -RecipientTypeDetails SharedMailbox -ResultSize Unlimited | Select-Object DisplayName,PrimarySmtpAddress",
       "Enumerate all shared mailboxes in the tenant.",
       "Useful during tenant discovery, license reclaim audits (shared mailboxes < 50 GB don't need a license), or verifying exact SMTP addresses.",
       "Get-EXOMailbox -RecipientTypeDetails SharedMailbox -ResultSize Unlimited\n-> Lists info@, billing@, support@ without user mailboxes."),
    _c("exo_dkim", "Check DKIM Signing Config", "Exchange Online", "PowerShell",
       "Get-DkimSigningConfig -Identity '{DOMAIN}' | Format-List Domain,Enabled,Selector1CNAME,Selector2CNAME,Status",
       "Verify DKIM selector CNAMEs and signing status.",
       "Run after receiving DMARC/DKIM failures (NDR 5.7.515) or when setting up email authentication for a customer domain.",
       "Get-DkimSigningConfig -Identity 'contoso.com' | Format-List Domain,Enabled,Selector1CNAME\n-> Copy Selector1CNAME to compare against Tab 4 DNS -> DKIM lookup."),
    _c("exo_accepted", "List Accepted Domains", "Exchange Online", "PowerShell",
       "Get-AcceptedDomain | Select-Object DomainName,DomainType,Default",
       "List Exchange Online accepted domains and routing types.",
       "Run on NDR 5.4.1 / 5.4.14 mail-loop tickets to verify whether a domain is Authoritative (all mailboxes in EXO) or InternalRelay (hybrid/split delivery).",
       "Get-AcceptedDomain\n-> Unexpected 'InternalRelay' on a cloud-only domain often explains mail routing loops."),

    # --- Active Directory (9) ---
    _c("ad_user", "Get AD User Status & Lockout", "Active Directory", "PowerShell",
       "Get-ADUser -Filter \"UserPrincipalName -eq '{UPN}'\" -Properties Enabled,LockedOut,PasswordExpired,PasswordLastSet,AccountExpirationDate,LastLogonDate,BadLogonCount | Format-List",
       "Check AD enablement, lockout, password age, and expiration.",
       "First check on hybrid AD tickets when a user cannot log into Windows, VPN, or M365. Separates LockedOut vs PasswordExpired vs AccountExpirationDate passed.",
       "Get-ADUser -Filter \"UserPrincipalName -eq 'alice@contoso.com'\" -Properties Enabled,LockedOut,PasswordExpired\n-> LockedOut: True means correlate with Event 4740 on the PDC Emulator."),
    _c("ad_lockouts", "List All Locked-Out AD Users", "Active Directory", "PowerShell",
       "Search-ADAccount -LockedOut | Select-Object Name,SamAccountName,DistinguishedName",
       "Find all currently locked-out accounts in Active Directory.",
       "Run during suspected password-spray attacks or when multiple users call in at once after a holiday or forced password policy update.",
       "Search-ADAccount -LockedOut\n-> Multiple lockouts across departments signals an external spray or broken service account."),
    _c("ad_groups", "Get AD User Group Memberships", "Active Directory", "PowerShell",
       "Get-ADPrincipalGroupMembership -Identity '{HOSTNAME}' | Select-Object Name,GroupScope",
       "List AD group memberships (replace placeholder with SamAccountName).",
       "Check when troubleshooting missing mapped drives, VPN access, GPO targeting, or Entra ID group-sync permissions.",
       "Get-ADPrincipalGroupMembership -Identity 'asmith' | Select-Object Name\n-> Verify membership in 'VPN-Users' or 'Share-Finance-RW'."),
    _c("ad_computer", "Get AD Computer Info", "Active Directory", "PowerShell",
       "Get-ADComputer -Identity '{HOSTNAME}' -Properties OperatingSystem,OperatingSystemVersion,LastLogonDate,IPv4Address,Enabled | Format-List",
       "Inspect AD computer object OS, IP, and last logon.",
       "Use to check whether a workstation object is stale, disabled, or running an outdated OS build before troubleshooting trust or GPO issues.",
       "Get-ADComputer -Identity 'WS-MTL-04' -Properties OperatingSystem,LastLogonDate\n-> LastLogonDate older than 90 days indicates a stale computer object."),
    _c("ad_dc", "Check Domain Controllers & Sites", "Active Directory", "PowerShell",
       "Get-ADDomainController -Filter * | Select-Object HostName,Site,IPv4Address,IsGlobalCatalog,IsReadOnly",
       "List all domain controllers and global catalog status.",
       "Run when inheriting a new AD environment or troubleshooting DNS, Kerberos, or site-affinity issues across branch offices.",
       "Get-ADDomainController -Filter *\n-> Confirms which DC is reachable per site and its IPv4Address."),
    _c("ad_repl", "Check AD Replication Summary", "Active Directory", "CMD",
       "repadmin /replsummary",
       "Quickly spot failing AD replication partners and delta lag.",
       "Run when password resets, new users, or GPO changes work on one DC but fail on another. Any non-zero 'fails' or huge 'largest delta' needs attention.",
       "repadmin /replsummary\n-> Healthy output shows 0 fails and largest delta under ~15–60 minutes."),
    _c("ad_dcdiag", "DC Health Check (dcdiag /q)", "Active Directory", "CMD",
       "dcdiag /q",
       "Run domain controller diagnostics showing only errors.",
       "Run elevated on a DC when troubleshooting slow logons, GPO failures (Event 1058/1129), or DNS/SYSVOL problems. '/q' hides passing noise so only real errors appear.",
       "dcdiag /q\n-> Empty output = all DC checks passed cleanly!"),
    _c("ad_gpo_result", "RSOP Group Policy Summary", "Active Directory", "CMD",
       "gpresult /r /scope:computer",
       "Display applied computer Group Policy Objects and security groups.",
       "Run on a workstation when a firewall rule, mapped drive, or Defender/security GPO didn't apply. Verify the GPO appears under 'Applied' rather than 'Filtered Out'.",
       "gpresult /r /scope:computer\n-> Check 'Last time Group Policy was applied' and the Applied GPO list."),
    _c("ad_whoami", "WhoAmI All (SID, Groups, Privs)", "Active Directory", "CMD",
       "whoami /all",
       "Show current user SID, group tokens, and privileges.",
       "Run after adding a user to an AD group or checking elevation ('SeDebugPrivilege') to confirm their active Kerberos token actually contains the new group.",
       "whoami /all\n-> If the newly added group is missing, the user must lock/unlock or sign out & back in."),

    # --- Intune / Endpoint (7) ---
    _c("intune_devices", "List User Intune Managed Devices", "Intune / Endpoint", "PowerShell",
       "Get-MgDeviceManagementManagedDevice -Filter \"userPrincipalName eq '{UPN}'\" | Select-Object DeviceName,OperatingSystem,OsVersion,ComplianceState,LastSyncDateTime",
       "Inspect Intune compliance and last check-in for a user's devices.",
       "Go-to check for AADSTS53000 / AADSTS50131 ('device not compliant') tickets to verify which device is non-compliant and when it last checked in.",
       "Get-MgDeviceManagementManagedDevice -Filter \"userPrincipalName eq 'alice@contoso.com'\"\n-> ComplianceState 'noncompliant' or stale LastSyncDateTime explains CA blocks."),
    _c("intune_device_name", "Find Intune Device by Hostname", "Intune / Endpoint", "PowerShell",
       "Get-MgDeviceManagementManagedDevice -Filter \"deviceName eq '{HOSTNAME}'\" | Format-List DeviceName,UserPrincipalName,ComplianceState,Encrypted,SerialNumber,LastSyncDateTime",
       "Look up Intune compliance, encryption, and serial number by hostname.",
       "Use when you have a laptop asset tag or hostname from a ticket and need to confirm its BitLocker encryption, compliance, or serial number for warranty claims.",
       "Get-MgDeviceManagementManagedDevice -Filter \"deviceName eq 'LT-MTL-22'\"\n-> Encrypted: False often triggers the compliance policy failure."),
    _c("intune_noncompliant", "List Non-Compliant Devices", "Intune / Endpoint", "PowerShell",
       "Get-MgDeviceManagementManagedDevice -Filter \"complianceState eq 'noncompliant'\" -Top 50 | Select-Object DeviceName,UserPrincipalName,OperatingSystem,LastSyncDateTime",
       "Show up to 50 non-compliant managed devices.",
       "Great for weekly MSP health reviews or verifying blast radius after pushing a new OS minimum-version or BitLocker compliance rule.",
       "Get-MgDeviceManagementManagedDevice -Filter \"complianceState eq 'noncompliant'\" -Top 20\n-> Sort by LastSyncDateTime to separate offline laptops from active failures."),
    _c("dsregcmd_status", "Hybrid/Entra Join Status (dsregcmd)", "Intune / Endpoint", "CMD",
       "dsregcmd /status",
       "Verify AzureAdJoined, DomainJoined, SSO/PRT, and MDM URLs.",
       "Run locally on Windows for SSO loops, Outlook asking for passwords repeatedly, or Intune enrollment errors (0x80180014). Look at AzureAdPrt: YES.",
       "dsregcmd /status\n-> Check AzureAdJoined: YES, DomainJoined: YES/NO, and AzureAdPrt: YES under SSO State."),
    _c("bitlocker_status", "Check BitLocker Status", "Intune / Endpoint", "CMD",
       "manage-bde -status",
       "Check encryption percentage and protectors on local volumes.",
       "Run elevated when Intune flags a PC as unencrypted or before BIOS/motherboard servicing so you know whether TPM + Recovery Password protectors are active.",
       "manage-bde -status\n-> Look for 'Percentage Encrypted: 100.0%' and 'Protection On'."),
    _c("installed_apps", "List Installed Software (Registry)", "Intune / Endpoint", "PowerShell",
       "Get-ItemProperty 'HKLM:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*','HKLM:\\Software\\WOW6432Node\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\*' -ErrorAction SilentlyContinue | Where-Object DisplayName | Select-Object DisplayName,DisplayVersion,Publisher | Sort-Object DisplayName",
       "Read installed Win32 applications cleanly without slow Win32_Product.",
       "Safe, fast inventory check for version verification, conflicting antivirus/VPN agents, or confirming an Intune Win32 deployment succeeded.",
       "Get-ItemProperty 'HKLM:\\...\\Uninstall\\*' | Where-Object DisplayName -like '*Zoom*'\n-> Never use Win32_Product (it triggers MSI repair side-effects)."),
    _c("uptime", "Check OS Version & Last Boot", "Intune / Endpoint", "PowerShell",
       "Get-CimInstance Win32_OperatingSystem | Select-Object CSName,Caption,Version,BuildNumber,LastBootUpTime",
       "Show Windows build and last boot timestamp.",
       "Quick reality check when a user claims 'I already rebooted' (Fast Startup doesn't reset LastBootUpTime!) or when verifying Windows 11 23H2/24H2 build numbers.",
       "Get-CimInstance Win32_OperatingSystem | Select-Object CSName,BuildNumber,LastBootUpTime\n-> LastBootUpTime 19 days ago confirms a true Restart (not Shut down) is needed."),

    # --- Windows Local & Events (10) ---
    _c("win_4625", "Recent Failed Logons (Event 4625)", "Windows Local & Events", "PowerShell",
       "Get-WinEvent -FilterHashtable @{LogName='Security';Id=4625;StartTime=(Get-Date).AddHours(-24)} -MaxEvents 20 | Select-Object TimeCreated,@{N='User';E={$_.Properties[5].Value}},@{N='SubStatus';E={'0x{0:X}' -f $_.Properties[9].Value}},@{N='SourceIP';E={$_.Properties[19].Value}}",
       "Review recent failed logons with SubStatus hex and source IP.",
       "Run elevated when investigating brute-force attempts, service-account failures, or recurring lockouts. Look up the SubStatus hex (e.g. 0xC000006A) in Tab 6.",
       "SubStatus 0xC000006A = wrong password · 0xC0000234 = locked out · check SourceIP to pinpoint the noisy client."),
    _c("win_4740", "Account Lockout Events (4740)", "Windows Local & Events", "PowerShell",
       "Get-WinEvent -FilterHashtable @{LogName='Security';Id=4740;StartTime=(Get-Date).AddDays(-2)} -MaxEvents 20 | Select-Object TimeCreated,@{N='Target';E={$_.Properties[0].Value}},@{N='CallerPC';E={$_.Properties[1].Value}}",
       "Identify the source workstation locking out an AD account.",
       "Run on the PDC Emulator domain controller whenever an AD account keeps re-locking after password resets. CallerPC reveals the culprit laptop or phone gateway.",
       "Target: 'asmith' | CallerPC: 'OLD-LAPTOP-02'\n-> Have the user disconnect stale Wi-Fi/mapped drives/Outlook creds on OLD-LAPTOP-02."),
    _c("win_crashes", "Recent Unexpected Reboots (41/6008)", "Windows Local & Events", "PowerShell",
       "Get-WinEvent -FilterHashtable @{LogName='System';Id=41,6008;StartTime=(Get-Date).AddDays(-7)} -MaxEvents 15 | Select-Object TimeCreated,Id,ProviderName,Message",
       "Check Kernel-Power 41 and unexpected shutdown 6008 events.",
       "Run on 'my PC keeps randomly restarting' tickets to confirm exact crash timestamps and pair with BugCheck Event 1001 or C:\\Windows\\Minidump.",
       "Event 41 at 09:14 followed by 6008 confirms sudden power loss, hard freeze, or BSOD (not a Windows Update reboot)."),
    _c("win_app_crash", "Recent Application Crashes (1000)", "Windows Local & Events", "PowerShell",
       "Get-WinEvent -FilterHashtable @{LogName='Application';Id=1000;StartTime=(Get-Date).AddDays(-3)} -MaxEvents 15 | Select-Object TimeCreated,Message",
       "Inspect recent faulting applications and modules.",
       "Use when Outlook, Teams, Chrome, or an LOB app closes silently. Look for 'Faulting module name' (e.g. an old PDF/antivirus COM add-in DLL).",
       "Faulting application: OUTLOOK.EXE | Faulting module: ntdll.dll or BadAddin.dll\n-> Disable the culprit add-in or run Office Online Repair."),
    _c("win_services_auto", "Stopped Automatic Services", "Windows Local & Events", "PowerShell",
       "Get-Service | Where-Object { $_.StartType -eq 'Automatic' -and $_.Status -ne 'Running' } | Select-Object Name,DisplayName,Status",
       "List Automatic startup services that are currently stopped.",
       "First check after a server reboot or when an app/SQL/backup agent won't respond. Note: delayed/trigger-start Windows services like sppsvc may safely stay stopped.",
       "Look for key business services like MSSQLSERVER, Veeam, PrintSpooler, or Netlogon showing Status='Stopped'."),
    _c("win_disk", "Free Disk Space (Local Drives)", "Windows Local & Events", "PowerShell",
       "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID,@{N='SizeGB';E={[math]::Round($_.Size/1GB,1)}},@{N='FreeGB';E={[math]::Round($_.FreeSpace/1GB,1)}}",
       "Check capacity and free GB on all fixed local drives.",
       "Run on 0x80070070 errors, failed Windows Updates, slow performance, or Exchange/SQL server alerts. Always keep at least 10–20 GB free on C:.",
       "DeviceID: C: | SizeGB: 237.5 | FreeGB: 2.1\n-> Clean temp/WU caches before retrying updates or installs."),
    _c("win_top_cpu", "Top 10 Processes by RAM / CPU", "Windows Local & Events", "PowerShell",
       "Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 10 Name,Id,@{N='RAM_MB';E={[math]::Round($_.WorkingSet64/1MB,1)}},CPU",
       "Identify top memory-consuming processes.",
       "Quick triage on sluggish servers or RDS hosts experiencing freezing or high paging. Immediately exposes runaway browsers, AV scans, or Java/SQL leaks.",
       "Name: chrome | RAM_MB: 4820.5 -> Confirm memory leak or orphaned tabs before restarting."),
    _c("win_certs", "Expiring Local Machine Certs (30d)", "Windows Local & Events", "PowerShell",
       "Get-ChildItem Cert:\\LocalMachine\\My | Where-Object { $_.NotAfter -lt (Get-Date).AddDays(30) } | Select-Object Subject,Thumbprint,NotAfter",
       "Find machine certificates expired or expiring within 30 days.",
       "Run on sudden TLS/HTTPS errors, broken RDS/VPN portals, or proactive monthly server maintenance to catch expiring certs before outages hit.",
       "Subject: CN=vpn.contoso.com | NotAfter: 2026-12-30\n-> Renew & bind the replacement certificate before expiry."),
    _c("win_local_admins", "List Local Administrators Group", "Windows Local & Events", "PowerShell",
       "Get-LocalGroupMember -Group 'Administrators' | Select-Object Name,ObjectClass,PrincipalSource",
       "Audit members of the local Administrators group.",
       "Essential security check during incident response, least-privilege reviews, or offboarding verification to catch unauthorized local admin accounts.",
       "Unexpected local user 'svc_temp' with PrincipalSource='Local' warrants immediate ticket verification."),
    _c("win_time_sync", "Check Windows Time Sync (w32tm)", "Windows Local & Events", "CMD",
       "w32tm /query /status",
       "Check NTP source, stratum, and last successful clock sync.",
       "Run immediately on Kerberos errors (0x25), TLS failures (0x80072F8F), or MFA TOTP codes failing. Clock skew > 5 minutes breaks authentication.",
       "Source: time.windows.com | Stratum: 4\n-> If Source says 'Local CMOS Clock', NTP is broken or UDP 123 is blocked."),

    # --- Network & DNS (10) ---
    _c("net_ipconfig", "Full IP & DNS Config (ipconfig /all)", "Network & DNS", "CMD",
       "ipconfig /all",
       "Display adapters, IPv4/IPv6, DHCP, gateway, and DNS servers.",
       "Baseline network snapshot on any connectivity, DHCP, VPN split-tunnel, or DNS ticket. Always check DNS Servers and DHCP Lease expiration first.",
       "IPv4: 169.254.x.x means DHCP failed (APIPA). Wrong public DNS on a domain-joined PC breaks AD/GPO."),
    _c("net_tnc_443", "Test TCP Port 443 Connectivity", "Network & DNS", "PowerShell",
       "Test-NetConnection -ComputerName '{DOMAIN}' -Port 443 | Select-Object ComputerName,RemoteAddress,RemotePort,TcpTestSucceeded,PingSucceeded",
       "Verify TCP 443 reachability to a host or domain.",
       "Use when an app, browser, or Graph/M365 endpoint times out (0x80072EFD). Distinguishes DNS failure vs firewall blocking HTTPS port 443.",
       "Test-NetConnection -ComputerName 'graph.microsoft.com' -Port 443\n-> TcpTestSucceeded: False means firewall/proxy is dropping outbound 443."),
    _c("net_tnc_ip", "Test Ping & Route to IP", "Network & DNS", "PowerShell",
       "Test-NetConnection -ComputerName '{IP}' -TraceRoute",
       "Run ICMP connectivity check and traceroute to an IP.",
       "Run when troubleshooting VPN drops, branch-to-branch routing issues, or high latency. Shows the exact hop where traffic stops responding.",
       "Test-NetConnection -ComputerName '10.10.20.1' -TraceRoute\n-> Inspect TraceRoute hops to see if packets leave via ISP instead of the VPN tunnel."),
    _c("net_dns_mx", "Resolve MX Records", "Network & DNS", "PowerShell",
       "Resolve-DnsName -Name '{DOMAIN}' -Type MX | Sort-Object Preference | Select-Object NameExchange,Preference,TTL",
       "Query mail exchanger records sorted by priority.",
       "Check during domain onboarding, mail migration, or 'not receiving external email' tickets. For M365, verify <domain>.mail.protection.outlook.com.",
       "Resolve-DnsName -Name 'contoso.com' -Type MX\n-> Old on-prem or GoDaddy MX left behind splits incoming mail."),
    _c("net_dns_txt", "Resolve TXT / SPF Records", "Network & DNS", "PowerShell",
       "Resolve-DnsName -Name '{DOMAIN}' -Type TXT | Select-Object -ExpandProperty Strings",
       "Inspect SPF and domain verification TXT records.",
       "Run on NDR 5.7.23 / SPF fail reports or when adding a third-party mailer (Mailchimp, SendGrid, CRM). Remember: a domain must have ONLY ONE v=spf1 record.",
       "Resolve-DnsName -Name 'contoso.com' -Type TXT\n-> Two separate v=spf1 records causes SPF permerror! Merge them into one."),
    _c("net_dns_dmarc", "Resolve DMARC Record", "Network & DNS", "PowerShell",
       "Resolve-DnsName -Name '_dmarc.{DOMAIN}' -Type TXT | Select-Object -ExpandProperty Strings",
       "Inspect DMARC policy (p=none/quarantine/reject).",
       "Use on NDR 5.7.515 bounces or email security audits to verify whether DMARC exists and how strict its enforcement policy (p=) is.",
       "Resolve-DnsName -Name '_dmarc.contoso.com' -Type TXT\n-> v=DMARC1; p=quarantine; rua=mailto:dmarc@contoso.com"),
    _c("net_dns_dkim", "Resolve M365 DKIM Selector 1", "Network & DNS", "PowerShell",
       "Resolve-DnsName -Name 'selector1._domainkey.{DOMAIN}' -Type CNAME",
       "Verify Microsoft 365 DKIM selector1 CNAME target.",
       "Check when enabling DKIM signing in Defender fails or mail headers show dkim=fail/none. Compare the returned NameHost with Get-DkimSigningConfig.",
       "Resolve-DnsName -Name 'selector1._domainkey.contoso.com' -Type CNAME\n-> Should point to selector1-contoso-com._domainkey.<tenant>.onmicrosoft.com."),
    _c("net_listening", "Listening TCP Ports + PID", "Network & DNS", "PowerShell",
       "Get-NetTCPConnection -State Listen | Select-Object LocalAddress,LocalPort,OwningProcess,@{N='Proc';E={(Get-Process -Id $_.OwningProcess -EA SilentlyContinue).Name}} | Sort-Object LocalPort",
       "List all listening TCP ports and owning process names.",
       "Useful when a local web service won't bind ('port already in use') or during security triage to verify unexpected open ports on a server.",
       "LocalPort 8080 | Proc 'node' -> Immediately reveals which process owns port 8080."),
    _c("net_routes", "Print IPv4 Routing Table", "Network & DNS", "CMD",
       "route print -4",
       "Inspect active IPv4 routes, VPN interfaces, and metrics.",
       "Run when split-tunnel VPN connects successfully but internal LAN/server subnets still time out — verify the internal subnet route points to the VPN gateway.",
       "route print -4\n-> Check Persistent Routes for stale static routes overriding DHCP/VPN."),
    _c("net_proxy", "Check WinHTTP System Proxy", "Network & DNS", "CMD",
       "netsh winhttp show proxy",
       "Show configured system-level WinHTTP proxy.",
       "Run when browsers work fine but SYSTEM services (Windows Update, Intune IME, Entra Connect) fail to reach Microsoft endpoints (0x80072EFD / 0x8024402F).",
       "netsh winhttp show proxy\n-> 'Direct access (no proxy server)' confirms no hidden WinHTTP proxy is blocking updates."),

    # --- Defender KQL (6) ---
    _c("kql_signins", "KQL: Failed Entra Sign-Ins (24h)", "Defender KQL", "KQL",
       "AADSignInEventsBeta\n| where Timestamp > ago(24h)\n| where AccountUpn == '{UPN}' and ErrorCode != 0\n| project Timestamp, Application, IPAddress, Country, ErrorCode, FailureReason, ConditionalAccessStatus\n| order by Timestamp desc",
       "Investigate failed sign-in attempts for a UPN over 24 hours.",
       "Paste into Microsoft Defender Advanced Hunting during phishing, spray, or CA troubleshooting to filter exact failures across countries, apps, and error codes.",
       "Filter ErrorCode == 50053 for lockouts or Country != 'CA' to spot foreign login attempts."),
    _c("kql_email", "KQL: Inbound Email Events (7d)", "Defender KQL", "KQL",
       "EmailEvents\n| where Timestamp > ago(7d)\n| where RecipientEmailAddress == '{UPN}'\n| project Timestamp, SenderFromAddress, Subject, DeliveryAction, ThreatTypes, SenderIPv4\n| order by Timestamp desc",
       "Review email deliveries, blocks, and threat verdicts.",
       "Faster and richer than basic Message Trace when hunting phishing campaigns or confirming whether Microsoft Defender blocked/junked a message.",
       "DeliveryAction == 'Blocked' with ThreatTypes == 'Phish' gives instant SenderIPv4 for IOC checks."),
    _c("kql_urls", "KQL: Clicked SafeLinks URLs (7d)", "Defender KQL", "KQL",
       "UrlClickEvents\n| where Timestamp > ago(7d)\n| where AccountUpn == '{UPN}'\n| project Timestamp, ActionType, Url, IsClickedThrough, IPAddress\n| order by Timestamp desc",
       "Audit clicked URLs and SafeLinks click-through actions.",
       "Crucial on phishing tickets when a user says 'I think I clicked the link' — confirms whether they actually clicked through the warning page.",
       "IsClickedThrough == true on a suspicious URL triggers immediate password reset & session revocation."),
    _c("kql_device_ip", "KQL: Device Network Connections to IP", "Defender KQL", "KQL",
       "DeviceNetworkEvents\n| where Timestamp > ago(7d)\n| where RemoteIP == '{IP}'\n| project Timestamp, DeviceName, InitiatingProcessAccountName, InitiatingProcessFileName, RemotePort, ActionType\n| order by Timestamp desc",
       "Hunt for endpoints communicating with a specific IP address.",
       "Run during incident response when a firewall or header analyzer flags a suspicious C2/sender IP to see which internal endpoints talked to it.",
       "Look for unexpected InitiatingProcessFileName (e.g. powershell.exe or rundll32.exe) connecting to an external IP."),
    _c("kql_device_logon", "KQL: Logons on Hostname (24h)", "Defender KQL", "KQL",
       "DeviceLogonEvents\n| where Timestamp > ago(24h)\n| where DeviceName has '{HOSTNAME}'\n| project Timestamp, AccountName, LogonType, ActionType, RemoteIP, FailureReason\n| order by Timestamp desc",
       "Check successful and failed logons on a specific endpoint.",
       "Use when tracking lateral movement, RDP access, or repeated failed logons on a server or workstation without opening Event Viewer manually.",
       "LogonType == 'RemoteInteractive' shows RDP logins with the caller's RemoteIP."),
    _c("kql_alerts", "KQL: Recent Defender Alerts (7d)", "Defender KQL", "KQL",
       "AlertInfo\n| where Timestamp > ago(7d)\n| project Timestamp, Title, Severity, Category, DetectionSource, ServiceSource\n| order by Timestamp desc\n| take 50",
       "List recent Defender XDR security alerts.",
       "Run at the start of a security triage shift to review the latest High/Medium alerts across Entra, Defender for Endpoint, and Defender for Office 365.",
       "Filter Severity in ('High', 'Medium') to focus on active escalations first."),
)


def _is_fr(language: str) -> bool:
    return str(language or "en").strip().lower().startswith("fr")


def render_command_template(template: str, values: dict[str, str]) -> str:
    """Substitute {UPN}, {GUID}, {IP}, {HOSTNAME}, {DOMAIN} placeholders with non-empty values."""
    rendered = template or ""
    for key in ("UPN", "GUID", "IP", "HOSTNAME", "DOMAIN"):
        val = str(values.get(key, "") or "").strip()
        if val:
            rendered = rendered.replace("{" + key + "}", val)
    return rendered


def parse_custom_commands_json(raw: str) -> list[CommandTemplate]:
    """Deserialize persisted custom commands JSON safely (recovers cleanly from bad JSON)."""
    text = (raw or "").strip()
    if not text:
        return []
    try:
        payload = json.loads(text)
    except Exception:
        return []
    if not isinstance(payload, list):
        return []
    result: list[CommandTemplate] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        tpl = str(item.get("template") or "").strip()
        if not title or not tpl:
            continue
        cid = str(item.get("id") or f"custom-{uuid.uuid4().hex[:8]}").strip()
        category = str(item.get("category") or "Custom").strip() or "Custom"
        shell = str(item.get("shell") or "PowerShell").strip()
        if shell not in ("PowerShell", "CMD", "KQL"):
            shell = "PowerShell"
        desc = str(item.get("description") or "").strip()
        when_to_use = str(item.get("when_to_use") or "").strip()
        example = str(item.get("example") or "").strip()
        result.append(
            CommandTemplate(
                id=cid,
                title=title,
                category=category,
                shell=shell,
                template=tpl,
                description=desc,
                is_custom=True,
                when_to_use=when_to_use,
                example=example,
            )
        )
    return result


def serialize_custom_commands_json(commands: Sequence[CommandTemplate]) -> str:
    """Serialize custom commands to compact UTF-8 JSON for SettingsService."""
    payload = [
        {
            "id": cmd.id or f"custom-{uuid.uuid4().hex[:8]}",
            "title": cmd.title.strip(),
            "category": cmd.category.strip() or "Custom",
            "shell": cmd.shell if cmd.shell in ("PowerShell", "CMD", "KQL") else "PowerShell",
            "template": cmd.template.strip(),
            "description": cmd.description.strip(),
            "when_to_use": cmd.when_to_use.strip(),
            "example": cmd.example.strip(),
        }
        for cmd in commands
        if cmd.title.strip() and cmd.template.strip()
    ]
    return json.dumps(payload, ensure_ascii=False)


def filter_commands(
    commands: Iterable[CommandTemplate],
    *,
    query: str = "",
    category: str = "All",
    shell: str = "All",
) -> list[CommandTemplate]:
    """Filter commands by search query, category (supports 'Custom'), and shell."""
    q = (query or "").strip().lower()
    cat = (category or "All").strip()
    sh = (shell or "All").strip()
    out: list[CommandTemplate] = []
    for cmd in commands:
        if cat == "Custom":
            if not cmd.is_custom:
                continue
        elif cat != "All" and cmd.category != cat:
            continue
        if sh != "All" and cmd.shell != sh:
            continue
        if q:
            hay = (
                f"{cmd.title} {cmd.category} {cmd.shell} {cmd.description} "
                f"{cmd.when_to_use} {cmd.example} {cmd.template}"
            ).lower()
            if q not in hay:
                continue
        out.append(cmd)
    return out


def format_command_insert(cmd: CommandTemplate, rendered: str, *, language: str = "en") -> str:
    """Format a rendered read-only command for ticket note insertion."""
    fr = _is_fr(language)
    note_tag = "Commande en lecture seule" if fr else "Read-Only Command"
    return f"# {cmd.title} ({cmd.shell} — {note_tag})\n{rendered.strip()}"


def format_command_learning_guide(
    cmd: CommandTemplate,
    *,
    language: str = "en",
) -> str:
    """Format the per-command 'When to Use & Real-World Example' learning box text."""
    fr = _is_fr(language)
    when_lbl = "Quand utiliser cette commande :" if fr else "When to Use This Command:"
    ex_lbl = "Exemple concret & quoi vérifier :" if fr else "Real-World Example & What to Look For:"
    when_text = (cmd.when_to_use or "").strip() or (
        cmd.description.strip()
        or ("Commande personnalisée — ajoutez une note via 'Edit Custom'." if fr else "Personal custom command — add notes via 'Edit Custom'.")
    )
    ex_text = (cmd.example or "").strip() or (
        cmd.template.strip()
    )
    return f"{when_lbl}\n{when_text}\n\n{ex_lbl}\n{ex_text}"
