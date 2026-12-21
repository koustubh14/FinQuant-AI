"""Read-only in-memory SecurityMasterStore with fast lookup, filtering, search, and stats."""

from datetime import datetime, timezone
from pathlib import Path

from app.core.config import ROOT
from app.financial.store import DEFAULT_SNAPSHOT_PATH as DEFAULT_FACTS_SNAPSHOT
from app.financial.store import FinancialFactStore
from app.research.registry import load_companies
from app.securities.schemas import (
    SecurityListResponse,
    SecurityMasterSnapshot,
    SecurityRecord,
    SecurityResearchCoverage,
    SecurityStatsResponse,
    SecuritySummary,
)

DEFAULT_SECURITY_MASTER_PATH = Path(__file__).resolve().parent / "data" / "security_master.json"
DEFAULT_STALE_DAYS = 14


def _load_research_coverage_map() -> dict[str, SecurityResearchCoverage]:
    """Build issuer-keyed research coverage from canonical registry & bundled snapshots (read-only)."""
    cov_map: dict[str, SecurityResearchCoverage] = {}
    companies = load_companies()

    # Read-only fact counts by company_id / ticker
    facts_by_company: dict[str, int] = {}
    verified_by_company: dict[str, int] = {}
    basis_by_company: dict[str, set[str]] = {}
    try:
        if DEFAULT_FACTS_SNAPSHOT.exists():
            fstore = FinancialFactStore(sqlite_path=None, snapshot_path=DEFAULT_FACTS_SNAPSHOT)
            fstore.load_snapshot()
            for fact in fstore.all_facts():
                cid = (fact.company_id or "").upper()
                if not cid:
                    continue
                facts_by_company[cid] = facts_by_company.get(cid, 0) + 1
                if getattr(fact, "validation_status", None) == "human_verified":
                    verified_by_company[cid] = verified_by_company.get(cid, 0) + 1
                if fact.accounting_standard:
                    basis_by_company.setdefault(cid, set()).add(fact.accounting_standard)
    except Exception:
        pass

    # Read-only filing manifest counts
    filings_reg: dict[str, int] = {}
    filings_ext: dict[str, int] = {}
    try:
        manifest_path = ROOT / "backend" / "app" / "research" / "data" / "source_manifest.json"
        if manifest_path.exists():
            import json

            raw = json.loads(manifest_path.read_text(encoding="utf-8"))
            docs = raw if isinstance(raw, list) else raw.get("documents", [])
            for d in docs:
                cid = str(d.get("company_id") or "").upper()
                if not cid:
                    continue
                filings_reg[cid] = filings_reg.get(cid, 0) + 1
                st = str(d.get("extraction_status") or d.get("ingestion_status") or "").lower()
                if st in {"extracted", "partial_ocr_required", "indexed", "ingested", "completed"}:
                    filings_ext[cid] = filings_ext.get(cid, 0) + 1
    except Exception:
        pass

    for co in companies:
        cid_u = co.company_id.upper()
        reg_n = filings_reg.get(cid_u, 0)
        ext_n = filings_ext.get(cid_u, 0)
        fact_n = facts_by_company.get(cid_u, 0)
        ver_n = verified_by_company.get(cid_u, 0)
        basis = sorted(basis_by_company.get(cid_u, set()))
        if ext_n > 0 and fact_n > 0:
            label = "Filings & financials indexed"
        elif ext_n > 0:
            label = "Filings indexed"
        elif fact_n > 0:
            label = "Financials indexed"
        else:
            label = "Tracked issuer · coverage incomplete"
        cov = SecurityResearchCoverage(
            in_research_corpus=ext_n > 0 or fact_n > 0,
            company_id=co.company_id,
            filings_registered=reg_n,
            filings_extracted=ext_n,
            facts_extracted=fact_n,
            human_verified_facts=ver_n,
            accounting_basis=basis,
            official_ir_url=co.official_ir_url,
            status_label=label,
        )
        cov_map[cid_u] = cov
        if co.nse_symbol:
            cov_map[f"SYM:{co.nse_symbol.upper()}"] = cov
    return cov_map


class SecurityMasterStore:
    """Thread-safe, read-only in-memory index over the versioned security-master snapshot."""

    def __init__(self, path: Path | None = DEFAULT_SECURITY_MASTER_PATH) -> None:
        self.path = path
        self.snapshot: SecurityMasterSnapshot | None = None
        self.securities: list[SecurityRecord] = []
        self._by_id: dict[str, SecurityRecord] = {}
        self._by_isin: dict[str, SecurityRecord] = {}
        self._by_nse: dict[str, SecurityRecord] = {}
        self._by_bse: dict[str, SecurityRecord] = {}
        self._by_bse_code: dict[str, SecurityRecord] = {}
        self._by_prev_sym: dict[str, list[SecurityRecord]] = {}
        self._coverage_map: dict[str, SecurityResearchCoverage] = {}
        self._load()

    def _load(self) -> None:
        if self.path is not None and self.path.exists():
            raw = self.path.read_text(encoding="utf-8")
            self.snapshot = SecurityMasterSnapshot.model_validate_json(raw)
            self.securities = list(self.snapshot.securities)
        else:
            # Minimal honest fallback from canonical registry if snapshot is absent
            from app.securities.ingestion import merge_security_records

            self.snapshot = merge_security_records(
                nse_main=[],
                nse_sme=[],
                bse_rows=[],
                canonical_companies=load_companies(),
                notes=["Fallback mode: security_master.json not found on disk."],
            )
            self.securities = list(self.snapshot.securities)

        self._by_id.clear()
        self._by_isin.clear()
        self._by_nse.clear()
        self._by_bse.clear()
        self._by_bse_code.clear()
        self._by_prev_sym.clear()

        for sec in self.securities:
            self._by_id[sec.security_id.upper()] = sec
            if sec.isin and sec.is_active:
                self._by_isin.setdefault(sec.isin.upper(), sec)
            elif sec.isin and sec.isin.upper() not in self._by_isin:
                self._by_isin[sec.isin.upper()] = sec
            if sec.nse_symbol:
                self._by_nse[sec.nse_symbol.upper()] = sec
            if sec.bse_symbol:
                self._by_bse[sec.bse_symbol.upper()] = sec
            if sec.bse_scrip_code:
                self._by_bse_code[sec.bse_scrip_code.upper()] = sec
            for prev in sec.previous_symbols:
                self._by_prev_sym.setdefault(prev.upper(), []).append(sec)

        self._coverage_map = _load_research_coverage_map()

    def _to_summary(self, sec: SecurityRecord) -> SecuritySummary:
        cov = (
            self._coverage_map.get(sec.issuer_id.upper())
            or (self._coverage_map.get(f"SYM:{sec.nse_symbol.upper()}") if sec.nse_symbol else None)
            or SecurityResearchCoverage()
        )
        return SecuritySummary(**sec.model_dump(), research_coverage=cov)

    def get_by_id(self, security_id: str) -> SecuritySummary | None:
        sec = self._by_id.get(security_id.strip().upper())
        return self._to_summary(sec) if sec else None

    def get_by_symbol(self, symbol: str, exchange: str | None = None) -> SecuritySummary | None:
        raw = symbol.strip().upper()
        exch_hint = exchange.strip().upper() if exchange else None
        if raw.endswith(".NS"):
            exch_hint = exch_hint or "NSE"
            raw = raw[:-3]
        elif raw.endswith(".BO"):
            exch_hint = exch_hint or "BSE"
            raw = raw[:-3]

        if raw in self._by_id:
            return self._to_summary(self._by_id[raw])
        if raw in self._by_isin:
            return self._to_summary(self._by_isin[raw])

        if exch_hint == "BSE":
            sec = self._by_bse.get(raw) or self._by_bse_code.get(raw) or self._by_nse.get(raw)
            if sec:
                return self._to_summary(sec)
        else:
            sec = self._by_nse.get(raw) or self._by_bse.get(raw) or self._by_bse_code.get(raw)
            if sec:
                return self._to_summary(sec)

        # Previous symbol fallback (e.g., TATAMOTORS -> TATAMOTORS_LEGACY)
        prev_hits = self._by_prev_sym.get(raw)
        if prev_hits:
            active = [s for s in prev_hits if s.is_active]
            return self._to_summary(active[0] if active else prev_hits[0])
        return None

    def resolve_to_yahoo(
        self, raw_symbol: str, exchange: str | None = None
    ) -> tuple[str, str, str, str, str | None, bool]:
        """Return (canonical_symbol, yahoo_symbol, legal_name, exchange, isin, is_active)."""
        s = raw_symbol.strip().upper()
        exch_pref = (exchange or "").strip().upper()
        if s.endswith(".BO"):
            exch_pref = exch_pref or "BSE"
        elif s.endswith(".NS"):
            exch_pref = exch_pref or "NSE"

        hit = self.get_by_symbol(s, exchange=exch_pref or None)
        if hit is not None:
            # Choose matching exchange listing explicitly
            canon_sym = (
                hit.nse_symbol or hit.bse_symbol or (hit.listings[0].symbol if hit.listings else s)
            )
            listing = None
            if exch_pref in {"NSE", "BSE"}:
                listing = next((el for el in hit.listings if el.exchange == exch_pref), None)
                if listing is None:
                    # Honor explicit exchange override even when snapshot only contains one venue
                    override_sym = (
                        f"{hit.bse_symbol or canon_sym}.BO"
                        if exch_pref == "BSE"
                        else f"{hit.nse_symbol or canon_sym}.NS"
                    )
                    return (
                        canon_sym,
                        override_sym,
                        hit.legal_name,
                        exch_pref,
                        hit.isin,
                        hit.is_active,
                    )
            if listing is None:
                listing = next((el for el in hit.listings if el.exchange == "NSE"), None) or (
                    hit.listings[0] if hit.listings else None
                )
            if listing is not None:
                return (
                    canon_sym,
                    listing.yahoo_symbol,
                    hit.legal_name,
                    listing.exchange,
                    hit.isin,
                    hit.is_active,
                )

        base = s.replace(".NS", "").replace(".BO", "")
        if s.endswith(".BO") or exch_pref == "BSE":
            return base, f"{base}.BO", base, "BSE", None, True
        return base, f"{base}.NS", base, "NSE", None, True

    def _score_match(self, sec: SecurityRecord, q_u: str, q_l: str) -> int:
        nse = (sec.nse_symbol or "").upper()
        bse = (sec.bse_symbol or "").upper()
        code = (sec.bse_scrip_code or "").upper()
        isin = (sec.isin or "").upper()
        name_l = sec.legal_name.lower()

        if q_u == nse or q_u == bse:
            return 100
        if q_u == isin and isin:
            return 98
        if q_u == code and code:
            return 96
        if nse.startswith(q_u) or bse.startswith(q_u):
            return 85
        if any(p.upper() == q_u for p in sec.previous_symbols):
            return 80
        if any(a.upper() == q_u for a in sec.aliases):
            return 78
        if name_l.startswith(q_l):
            return 72
        if any(tok.startswith(q_l) for tok in name_l.split()):
            return 65
        if q_u in nse or q_u in bse or q_u in isin or q_u in code:
            return 55
        if q_l in name_l:
            return 45
        if any(q_l in a.lower() for a in sec.aliases):
            return 40
        if any(q_l in pn.lower() for pn in sec.previous_names):
            return 35
        return 0

    def search(
        self,
        q: str,
        *,
        limit: int = 20,
        exchange: str | None = None,
        segment: str | None = None,
        include_sme: bool = True,
        include_historical: bool = True,
    ) -> tuple[list[SecuritySummary], int]:
        q_clean = q.strip()
        if not q_clean:
            return [], 0
        q_u = q_clean.upper()
        q_l = q_clean.lower()
        scored: list[tuple[int, int, str, SecurityRecord]] = []
        for sec in self.securities:
            if not include_sme and sec.is_sme:
                continue
            if not include_historical and not sec.is_active:
                continue
            if not self._matches_exchange(sec, exchange):
                continue
            if segment and segment.upper() != "ALL" and sec.market_segment != segment.upper():
                continue
            score = self._score_match(sec, q_u, q_l)
            if score > 0:
                # Boost active securities and research-covered issuers slightly on ties
                active_boost = 1 if sec.is_active else 0
                scored.append((score, active_boost, sec.nse_symbol or sec.bse_symbol or "", sec))
        scored.sort(key=lambda t: (-t[0], -t[1], t[2]))
        total = len(scored)
        results = [self._to_summary(t[3]) for t in scored[:limit]]
        return results, total

    @staticmethod
    def _matches_exchange(sec: SecurityRecord, exchange: str | None) -> bool:
        if not exchange or exchange.upper() == "ALL":
            return True
        ex = exchange.upper()
        if ex == "NSE":
            return sec.exchange in {"NSE", "NSE/BSE"}
        if ex == "BSE":
            return sec.exchange in {"BSE", "NSE/BSE"}
        if ex in {"BOTH", "NSE/BSE", "DUAL"}:
            return sec.exchange == "NSE/BSE"
        return True

    def list_securities(
        self,
        *,
        q: str | None = None,
        exchange: str | None = None,
        segment: str | None = None,
        instrument_type: str | None = "ordinary_equity",
        listing_status: str | None = "active",
        sector: str | None = None,
        include_sme: bool = False,
        limit: int = 25,
        cursor: str | None = None,
    ) -> SecurityListResponse:
        offset = 0
        if cursor:
            try:
                offset = max(0, int(cursor))
            except ValueError:
                offset = 0

        filtered: list[SecurityRecord] = []
        q_clean = (q or "").strip()
        q_u = q_clean.upper()
        q_l = q_clean.lower()

        seg_u = (segment or "").strip().upper()
        status_l = (listing_status or "").strip().lower()
        inst_l = (instrument_type or "").strip().lower()
        sec_l = (sector or "").strip().lower()

        scored_pairs: list[tuple[int, SecurityRecord]] = []
        for sec in self.securities:
            if not self._matches_exchange(sec, exchange):
                continue
            if seg_u and seg_u != "ALL":
                if sec.market_segment != seg_u:
                    continue
            elif not include_sme and sec.is_sme:
                continue
            if inst_l and inst_l != "all" and sec.instrument_type != inst_l:
                continue
            if status_l and status_l != "all":
                if status_l == "inactive":
                    if sec.is_active:
                        continue
                elif sec.listing_status != status_l:
                    continue
            if sec_l and sec_l != "all":
                if (sec.sector or "").lower() != sec_l:
                    continue
            if q_clean:
                sc = self._score_match(sec, q_u, q_l)
                if sc <= 0:
                    continue
                scored_pairs.append((sc, sec))
            else:
                filtered.append(sec)

        if q_clean:
            scored_pairs.sort(
                key=lambda t: (-t[0], not t[1].is_active, t[1].nse_symbol or t[1].bse_symbol or "")
            )
            filtered = [t[1] for t in scored_pairs]

        total = len(filtered)
        page = filtered[offset : offset + limit]
        next_cursor = str(offset + limit) if (offset + limit) < total else None
        meta = self.snapshot.metadata if self.snapshot else None
        return SecurityListResponse(
            items=[self._to_summary(s) for s in page],
            total_matching=total,
            limit=limit,
            next_cursor=next_cursor,
            snapshot_version=meta.snapshot_version if meta else "unknown",
            last_synced_at=meta.generated_at if meta else "",
        )

    def get_stats(self) -> SecurityStatsResponse:
        meta = self.snapshot.metadata if self.snapshot else None
        gen_at = meta.generated_at if meta else datetime.now(timezone.utc).isoformat()
        try:
            gen_dt = datetime.fromisoformat(gen_at.replace("Z", "+00:00"))
            if gen_dt.tzinfo is None:
                gen_dt = gen_dt.replace(tzinfo=timezone.utc)
            age_days = max(0, (datetime.now(timezone.utc) - gen_dt).days)
        except Exception:
            age_days = 999

        secs = self.securities
        unique_issuers = len({s.issuer_id for s in secs})
        active_ord = sum(1 for s in secs if s.is_active and s.instrument_type == "ordinary_equity")
        nse_listed = sum(1 for s in secs if s.exchange in {"NSE", "NSE/BSE"} and s.is_active)
        bse_listed = sum(1 for s in secs if s.exchange in {"BSE", "NSE/BSE"} and s.is_active)
        nse_only = sum(1 for s in secs if s.exchange == "NSE" and s.is_active)
        bse_only = sum(1 for s in secs if s.exchange == "BSE" and s.is_active)
        dual = sum(1 for s in secs if s.exchange == "NSE/BSE" and s.is_active)
        mainboard = sum(1 for s in secs if s.market_segment == "MAINBOARD" and s.is_active)
        sme = sum(1 for s in secs if s.is_sme and s.is_active)
        susp_hist = sum(1 for s in secs if not s.is_active)
        missing_isin = sum(1 for s in secs if not s.isin)

        seen_cov_ids: set[str] = set()
        research_covered = 0
        filings_indexed = 0
        facts_indexed = 0
        for cov in self._coverage_map.values():
            if not cov.company_id or cov.company_id in seen_cov_ids:
                continue
            seen_cov_ids.add(cov.company_id)
            if cov.in_research_corpus:
                research_covered += 1
            if cov.filings_extracted > 0:
                filings_indexed += 1
            if cov.facts_extracted > 0:
                facts_indexed += 1

        return SecurityStatsResponse(
            snapshot_version=meta.snapshot_version if meta else "unknown",
            checksum_sha256=meta.checksum_sha256 if meta else "",
            last_synced_at=gen_at,
            age_days=age_days,
            is_stale=age_days > DEFAULT_STALE_DAYS,
            stale_threshold_days=DEFAULT_STALE_DAYS,
            total_securities=len(secs),
            unique_issuers=unique_issuers,
            active_ordinary_equities=active_ord,
            nse_listed_count=nse_listed,
            bse_listed_count=bse_listed,
            nse_only_count=nse_only,
            bse_only_count=bse_only,
            dual_listed_count=dual,
            mainboard_count=mainboard,
            sme_count=sme,
            suspended_or_historical_count=susp_hist,
            excluded_non_equity_count=meta.excluded_non_equity_count if meta else 0,
            missing_isin_count=missing_isin,
            research_covered_issuers=research_covered,
            filings_indexed_issuers=filings_indexed,
            facts_indexed_issuers=facts_indexed,
            sources=meta.sources if meta else [],
        )
