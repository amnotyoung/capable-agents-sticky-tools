"""Durable, shared reservation ledger. Caps include failures and ambiguous attempts."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from .provider import ProviderError, canonical

class Budget:
    def __init__(self, path, cap=400.0, attempt_cap=1097600):
        self.path = str(path); self.cap = cap; self.attempt_cap = attempt_cap
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS charges (id TEXT PRIMARY KEY, bound REAL NOT NULL, status TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS limits (cap REAL, attempts INTEGER)')
            row=db.execute('SELECT cap,attempts FROM limits').fetchone()
            if row is None: db.execute('INSERT INTO limits VALUES (?,?)',(cap,attempt_cap))
            elif row != (cap,attempt_cap): raise ProviderError('Cannot change frozen budget limits')
    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.path, timeout=60)
        try:
            with db: yield db
        finally: db.close()
    def reserve(self, key, request, max_output):
        # UTF-8 bytes bound text token count; extra margin covers message framing.
        tokens=len(canonical(request).encode('utf-8'))+8192
        bound=(tokens*(0.25 if tokens>272000 else 0.125)+max_output*(0.75 if tokens>272000 else 0.50))/1e6
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            count,total=db.execute('SELECT COUNT(*),COALESCE(SUM(bound),0) FROM charges').fetchone()
            if count>=self.attempt_cap or total+bound>self.cap: raise ProviderError('Frozen batch budget exhausted; no request sent')
            db.execute('INSERT INTO charges VALUES (?,?,?)',(key,bound,'reserved_or_unknown'))
        return bound
    def settle(self,key,records):
        result=next((r for r in reversed(records) if r.get('record_type')=='result'),None)
        if result is None or not result.get('usage'): return
        u=result['usage']; n=u.get('input_tokens',0); m=u.get('output_tokens',0)
        # Treat all input as the higher cache-write price; cap is deliberately conservative.
        bound=(n*(0.25 if n>272000 else 0.125)+m*(0.75 if n>272000 else 0.50))/1e6
        with self.connect() as db:
            db.execute('UPDATE charges SET bound=?,status=? WHERE id=?',(bound,'returned_usage_upper_estimate',key))
    def status(self):
        with self.connect() as db:
            count,total=db.execute('SELECT COUNT(*),COALESCE(SUM(bound),0) FROM charges').fetchone()
            unknown=db.execute("SELECT COUNT(*) FROM charges WHERE status='reserved_or_unknown'").fetchone()[0]
        return {'attempts':count,'conservative_usd':total,'unknown_or_inflight_attempts':unknown,'cap_usd':self.cap}
