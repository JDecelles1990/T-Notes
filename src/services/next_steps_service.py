"""Adaptive next-step troubleshooting checklist generator (pure Python)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import time
import unicodedata
from typing import Any

from src.services.ticket_context_builder import TicketContext

_FR_MARKERS = frozenset(
    {
        "bonjour",
        "merci",
        "compte",
        "boite",
        "courriel",
        "mot",
        "passe",
        "erreur",
        "reseau",
        "impossible",
        "verifier",
        "utilisateur",
        "poste",
        "connexion",
        "acces",
        "partagee",
        "depuis",
        "probleme",
        "ne",
        "pas",
        "pour",
        "avec",
        "sans",
        "dans",
    }
)

_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "into",
        "that",
        "this",
        "check",
        "verify",
        "user",
        "les",
        "des",
        "une",
        "pour",
        "avec",
        "dans",
        "sur",
        "par",
        "verifier",
        "tester",
        "utilisateur",
    }
)

_STEP_PREFIX_RE = re.compile(r"^\s*(?:(?:[-*•]+|\d+[.)]|\[[ xX✓✔]?\])\s*)+")

_PLAYBOOKS: dict[str, dict[str, Any]] = {
    "Exchange / Mailbox": {
        "keywords": (
            "exchange",
            "mailbox",
            "shared mailbox",
            "boite",
            "courriel",
            "outlook",
            "ost",
            "smtp",
            "ndr",
            "bounce",
            "rebond",
            "forwarding",
            "transfert",
            "quota",
            "autodiscover",
            "oof",
            "repondeur",
            "mail flow",
        ),
        "en": (
            "Verify primary SMTP, alias, and mailbox quota in Exchange Online",
            "Check inbox rules and external forwarding / auto-reply configuration",
            "Run Message Trace for recent failed or quarantined deliveries",
            "Test Outlook on the Web (OWA) to isolate client profile vs. server issue",
            "Confirm Full Access / Send As delegation permissions and Automapping",
        ),
        "fr": (
            "Vérifier l'adresse SMTP principale, les alias et le quota de boîte Exchange Online",
            "Contrôler les règles de boîte de réception et le transfert externe / répondeur",
            "Exécuter un suivi de message (Message Trace) pour les envois bloqués",
            "Tester Outlook sur le Web (OWA) pour isoler le profil client du serveur",
            "Valider les délégations Accès total / Envoyer en tant que et l'automappage",
        ),
    },
    "Entra ID / Auth": {
        "keywords": (
            "entra",
            "azure ad",
            "mfa",
            "2fa",
            "authenticator",
            "lockout",
            "locked out",
            "compte bloque",
            "verrouille",
            "conditional access",
            "acces conditionnel",
            "aadsts",
            "sign-in",
            "signin",
            "connexion",
            "sspr",
            "password",
            "mot de passe",
            "token",
            "session",
        ),
        "en": (
            "Inspect Entra ID sign-in logs and exact AADSTS failure code",
            "Verify Conditional Access policies and MFA registration methods",
            "Check account enabled state, lockout status, and last password change",
            "Revoke active refresh tokens and test sign-in in an InPrivate browser",
            "Confirm hybrid password hash sync / AD Connect health if synced",
        ),
        "fr": (
            "Consulter les journaux de connexion Entra ID et le code AADSTS exact",
            "Vérifier les politiques d'accès conditionnel et les méthodes MFA inscrites",
            "Contrôler l'état du compte (activé/verrouillé) et la date du mot de passe",
            "Révoquer les sessions actives et tester la connexion en navigation privée",
            "Vérifier la synchronisation hybride (AD Connect / PHS) si compte synchronisé",
        ),
    },
    "Intune / Endpoint": {
        "keywords": (
            "intune",
            "endpoint",
            "device",
            "poste",
            "laptop",
            "portable",
            "compliance",
            "conformite",
            "bitlocker",
            "autopilot",
            "company portal",
            "portail d'entreprise",
            "windows update",
            "bsod",
            "driver",
            "disk",
            "disque",
            "defender",
        ),
        "en": (
            "Verify Intune device enrollment, last check-in time, and compliance state",
            "Trigger Company Portal policy sync and inspect dsregcmd /status",
            "Check Windows Event Viewer System/Application logs for recent critical errors",
            "Confirm BitLocker recovery key escrow and free system drive space",
            "Verify pending OS updates, reboot uptime, and Endpoint Security posture",
        ),
        "fr": (
            "Vérifier l'enrôlement Intune, la dernière synchronisation et la conformité",
            "Forcer une synchro dans le Portail d'entreprise et vérifier dsregcmd /status",
            "Inspecter l'Observateur d'événements Windows (Système/Application)",
            "Confirmer la sauvegarde BitLocker et l'espace disque disponible",
            "Valider les mises à jour Windows en attente et le délai depuis le redémarrage",
        ),
    },
    "Network / VPN": {
        "keywords": (
            "vpn",
            "network",
            "reseau",
            "dns",
            "dhcp",
            "wifi",
            "wi-fi",
            "firewall",
            "pare-feu",
            "forticlient",
            "anyconnect",
            "wireguard",
            "ping",
            "latency",
            "latence",
            "packet",
            "gateway",
            "passerelle",
            "proxy",
            "split tunnel",
        ),
        "en": (
            "Verify public IP, local gateway reachability, and DNS resolution (nslookup)",
            "Test VPN tunnel authentication and split-tunnel / internal route table",
            "Compare behavior on hotspot vs. corporate Wi-Fi/wired connection",
            "Check firewall rules, proxy settings, and TLS inspection exclusions",
            "Capture traceroute / TCP port test to target service endpoint",
        ),
        "fr": (
            "Vérifier l'IP publique, la passerelle locale et la résolution DNS (nslookup)",
            "Tester l'authentification VPN et le routage des sous-réseaux internes",
            "Comparer la connexion sur partage de connexion mobile vs réseau local",
            "Contrôler les règles de pare-feu, proxy et exclusions d'inspection TLS",
            "Effectuer un test de port TCP / traceroute vers la cible applicative",
        ),
    },
    "Active Directory": {
        "keywords": (
            "active directory",
            "gpo",
            "domain controller",
            "controleur de domaine",
            "kerberos",
            "ntlm",
            "ldap",
            "aduc",
            "ad connect",
            "sysvol",
            "netlogon",
            "dfs",
            "smb",
            "rdp",
            "trust",
            "ou",
        ),
        "en": (
            "Verify AD user account flags, badPwdCount, and lockout timestamp on PDC",
            "Check AD replication health (repadmin /replsummary) and DNS SRV records",
            "Run gpresult /r to confirm applied GPOs and security group memberships",
            "Verify Entra Connect / hybrid sync status and immutableId alignment",
            "Test Kerberos ticket / SMB access and clear stale cached credentials",
        ),
        "fr": (
            "Vérifier les attributs AD (badPwdCount, verrouillage, expiration) sur le PDC",
            "Contrôler la réplication AD (repadmin /replsummary) et les entrées DNS",
            "Exécuter gpresult /r pour valider les GPO appliquées et les groupes",
            "Vérifier l'état d'Entra Connect et la correspondance des attributs hybrides",
            "Tester l'accès Kerberos / SMB et purger les identifiants mis en cache",
        ),
    },
    "General Triage": {
        "keywords": (),
        "en": (
            "Confirm exact scope (single user vs. tenant-wide) and symptom start time",
            "Collect exact error text, timestamp, and correlation ID or screenshot",
            "Test reproduction in a clean browser session or alternate endpoint",
            "Verify recent service health advisories, license status, or config changes",
        ),
        "fr": (
            "Confirmer l'étendue exacte (utilisateur unique vs multi-utilisateurs) et l'heure de début",
            "Recueillir le message d'erreur exact, l'horodatage et une capture d'écran",
            "Tenter de reproduire le problème en session privée ou sur un autre poste",
            "Vérifier l'état de santé des services, les licences et les changements récents",
        ),
    },
}

_NEXT_STEPS_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "category": {"type": "string"},
        "steps": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["category", "steps"],
}

_NEXT_STEPS_SYSTEM_PROMPT = (
    "You are an MSP L2/L3 troubleshooting assistant. Review the active ticket summary "
    "(including completed checklist items, open checklist items, triage pills, and latest "
    "M365 diagnostic output) and propose 2 to 4 concrete, non-redundant next "
    "troubleshooting steps in the active ticket's primary language (Canadian English or "
    "Canadian French - Quebec). Never repeat any item already completed or listed in the "
    "open checklist or notes. Keep each step under 110 characters without leading bullets "
    "or '[ ]' prefixes. Return strict JSON matching the schema."
)


@dataclass(frozen=True)
class NextStepsResult:
    """Adaptive troubleshooting steps returned by NextStepsService."""

    category: str
    steps: tuple[str, ...]
    engine: str  # "ollama" | "rules"
    elapsed_ms: int


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _tokenize(text: str) -> set[str]:
    folded = _strip_accents((text or "").casefold())
    tokens = re.findall(r"[a-z0-9]+", folded)
    return {t for t in tokens if len(t) >= 2 and t not in _STOPWORDS}


def _detect_fr_ca(text: str) -> bool:
    folded = _strip_accents((text or "").casefold())
    words = re.findall(r"[a-z]{2,}", folded)
    if not words:
        return False
    hits = sum(1 for w in words if w in _FR_MARKERS)
    if re.search(r"[àâçéèêëîïôùûüÿœæ]", (text or "").casefold()):
        hits += 2
    return hits >= 2


def _clean_step_text(raw: str) -> str:
    cleaned = _STEP_PREFIX_RE.sub("", " ".join(str(raw or "").split())).strip()
    if len(cleaned) > 110:
        cleaned = cleaned[:109].rstrip() + "…"
    return cleaned


class NextStepsService:
    """Generates non-redundant MSP next troubleshooting steps from TicketContext."""

    def __init__(self, ollama_client: Any = None) -> None:
        self._ollama_client = ollama_client

    def generate_steps(
        self,
        context: TicketContext,
        *,
        max_steps: int = 4,
        use_ollama: bool = True,
    ) -> NextStepsResult:
        """Produce 2..max_steps non-redundant steps via Ollama (when online) or offline rules."""
        started = time.monotonic()
        cap = max(1, min(5, int(max_steps)))
        existing_tokens = self._collect_existing_tokens(context)
        combined = f"{context.title} {context.clean_text}".strip()

        if (
            use_ollama
            and len(combined) >= 15
            and self._ollama_client is not None
            and self._safe_is_online()
        ):
            ollama_res = self._generate_with_ollama(
                context=context,
                existing_tokens=existing_tokens,
                max_steps=cap,
                started=started,
            )
            if ollama_res is not None:
                return ollama_res

        category, steps = self._generate_rules(
            context=context,
            existing_token_sets=existing_tokens,
            max_steps=cap,
        )
        elapsed_ms = max(1, int(round((time.monotonic() - started) * 1000)))
        return NextStepsResult(
            category=category,
            steps=steps,
            engine="rules",
            elapsed_ms=elapsed_ms,
        )

    def _safe_is_online(self) -> bool:
        try:
            return bool(self._ollama_client.is_online())
        except Exception:
            return False

    @staticmethod
    def _collect_existing_tokens(context: TicketContext) -> list[set[str]]:
        token_sets: list[set[str]] = []
        for item in (*context.checklist_done, *context.checklist_open):
            toks = _tokenize(item)
            if toks:
                token_sets.append(toks)
        for line in (context.clean_text or "").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            toks = _tokenize(stripped)
            if len(toks) >= 3:
                token_sets.append(toks)
        return token_sets

    @staticmethod
    def _is_redundant(step: str, existing_token_sets: list[set[str]]) -> bool:
        step_tokens = _tokenize(step)
        if not step_tokens:
            return True
        for existing in existing_token_sets:
            if not existing:
                continue
            overlap = len(step_tokens & existing)
            ratio = overlap / min(len(step_tokens), len(existing))
            if ratio >= 0.6:
                return True
        return False

    def _filter_dedup(
        self,
        candidates: list[str],
        existing_token_sets: list[set[str]],
        *,
        max_steps: int,
    ) -> tuple[str, ...]:
        accepted: list[str] = []
        seen_sets = list(existing_token_sets)
        for raw in candidates:
            cleaned = _clean_step_text(raw)
            if not cleaned:
                continue
            if self._is_redundant(cleaned, seen_sets):
                continue
            accepted.append(cleaned)
            seen_sets.append(_tokenize(cleaned))
            if len(accepted) >= max_steps:
                break
        return tuple(accepted)

    @staticmethod
    def _classify_category(context: TicketContext) -> str:
        blob = _strip_accents(
            f"{context.title} {context.clean_text} {context.last_m365_summary}".casefold()
        )
        best_cat = "General Triage"
        best_score = 0
        for category, spec in _PLAYBOOKS.items():
            keywords = spec.get("keywords", ())
            if not keywords:
                continue
            score = 0
            for kw in keywords:
                if " " in kw:
                    if kw in blob:
                        score += 2
                elif re.search(r"\b" + re.escape(kw) + r"\b", blob):
                    score += 1
            if score > best_score:
                best_score = score
                best_cat = category
        return best_cat

    def _generate_rules(
        self,
        *,
        context: TicketContext,
        existing_token_sets: list[set[str]],
        max_steps: int,
    ) -> tuple[str, tuple[str, ...]]:
        category = self._classify_category(context)
        is_fr = _detect_fr_ca(f"{context.title} {context.clean_text}")
        lang_key = "fr" if is_fr else "en"

        primary_pool = list(_PLAYBOOKS[category][lang_key])
        if category != "General Triage":
            primary_pool.extend(_PLAYBOOKS["General Triage"][lang_key])

        steps = self._filter_dedup(primary_pool, existing_token_sets, max_steps=max_steps)
        return category, steps

    def _generate_with_ollama(
        self,
        *,
        context: TicketContext,
        existing_tokens: list[set[str]],
        max_steps: int,
        started: float,
    ) -> NextStepsResult | None:
        user_prompt = (
            f"Max Steps: {max_steps}\n\n"
            f"{context.to_summary_block(max_body_chars=3000)}"
        )
        try:
            raw = self._ollama_client.chat(
                _NEXT_STEPS_SYSTEM_PROMPT,
                user_prompt,
                json_schema=_NEXT_STEPS_JSON_SCHEMA,
                num_ctx=4096,
                temperature=0.2,
                timeout=20.0,
            )
            parsed = json.loads(raw)
        except Exception:
            return None

        if not isinstance(parsed, dict):
            return None

        raw_steps = parsed.get("steps")
        if not isinstance(raw_steps, list):
            return None

        deduped = self._filter_dedup(
            [str(s) for s in raw_steps if isinstance(s, str)],
            existing_tokens,
            max_steps=max_steps,
        )
        if not deduped:
            return None

        raw_category = " ".join(str(parsed.get("category", "")).split()).strip()
        category = raw_category or self._classify_category(context)
        elapsed_ms = max(1, int(round((time.monotonic() - started) * 1000)))
        return NextStepsResult(
            category=category,
            steps=deduped,
            engine="ollama",
            elapsed_ms=elapsed_ms,
        )
