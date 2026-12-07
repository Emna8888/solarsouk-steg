"""Contract integration tests.

Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import json
import os
import secrets
from pathlib import Path

import pytest
from dotenv import load_dotenv
from web3 import Web3
from web3.exceptions import ContractLogicError


ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

artifact_path = ROOT_DIR / "contracts" / "artifacts" / "TuniSovereignLedger.json"

with artifact_path.open("r", encoding="utf-8") as file:
    artifact = json.load(file)

rpc_url = os.getenv("WEB3_RPC_URL", "http://127.0.0.1:8545")
w3 = Web3(Web3.HTTPProvider(rpc_url))

if not w3.is_connected():
    raise ConnectionError(f"Cannot connect to Anvil at {rpc_url}")

if w3.eth.chain_id != 31337:
    raise ValueError("This test must run on local Anvil")

contract = w3.eth.contract(
    address=Web3.to_checksum_address(artifact["contractAddress"]),
    abi=artifact["abi"],
)

account = w3.eth.accounts[0]


def test_contract_rejects_quota_violation():
    """The contract must reject allocated energy above the quota."""

    with pytest.raises(ContractLogicError):
        contract.functions.anchorZKSettlement(
            bytes.fromhex("aa" * 32),
            "Kasserine",
            "test-quota",
            5000,
            4200,
        ).call({"from": account})


def test_contract_rejects_duplicate_commitment():
    """The contract must reject a commitment that already exists."""

    commitment = secrets.token_bytes(32)

    tx_hash = contract.functions.anchorZKSettlement(
        commitment,
        "Kasserine",
        "test-duplicate",
        100,
        200,
    ).transact({"from": account})

    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)
    assert receipt.status == 1

    with pytest.raises(ContractLogicError):
        contract.functions.anchorZKSettlement(
            commitment,
            "Kasserine",
            "test-duplicate-again",
            100,
            200,
        ).call({"from": account})
