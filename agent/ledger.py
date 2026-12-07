"""Règlement (contrat C6) : fonctions de Ritej (contracts/web3_zk_client.py), avec mode simulé.

LEDGER_BACKEND=chain : appelle anchor_settlement (Anvil doit tourner).
Sinon (défaut) : mode simulé, pour les tests et la démo sans blockchain.

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""
import hashlib
import json
import os
import secrets


def ledger_mode() -> str:
    return "chain" if os.getenv("LEDGER_BACKEND", "mock").lower() == "chain" else "mock"


def _replica(private: dict, salt: str) -> str:
    """Copie locale de make_commitment (Ritej) : SHA-256 du JSON trié de `private`, puis "|" et le sel."""
    canonical = json.dumps(private, sort_keys=True, separators=(",", ":"))
    return "0x" + hashlib.sha256(f"{canonical}|{salt}".encode("utf-8")).hexdigest()


def commit(private: dict, salt: str) -> str:
    """Utilise make_commitment de Ritej si elle est dans le dépôt, sinon sa copie locale."""
    try:
        from contracts.web3_zk_client import make_commitment
    except ImportError:
        return _replica(private, salt)
    return make_commitment(private, salt)


def anchor(commitment_hash: str, governorate: str, thread_id: str, allocated: int, max_quota: int) -> dict:
    """Renvoie {"tx_hash", "block_number", "mode"}."""
    if ledger_mode() == "chain":
        from contracts.web3_zk_client import anchor_settlement

        r = anchor_settlement(commitment_hash, governorate, thread_id, allocated, max_quota)
        tx = str(r["tx_hash"])
        if not tx.startswith("0x"):
            tx = "0x" + tx
        return {
            "tx_hash": tx, 
            "block_number": int(r["block_number"]), 
            "mode": "chain",
            "network_name": "Foundry-Anvil-Local"
        }
    
    return {
        "tx_hash": "0x" + secrets.token_hex(32), 
        "block_number": 12, 
        "mode": "mock",
        "mock": True
    }
