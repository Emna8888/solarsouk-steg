"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""


import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from web3 import Web3


# Project configuration
ROOT_DIR = Path(__file__).resolve().parents[1]
ARTIFACT_PATH = ROOT_DIR / "contracts" / "artifacts" / "TuniSovereignLedger.json"

load_dotenv(ROOT_DIR / ".env")


def make_commitment(private: dict, salt: str) -> str:
    """
    Create a SHA-256 commitment from private settlement data.

    The private data and salt stay off-chain.
    This is a salted commitment, not a zero-knowledge proof.
    """
    required_fields = {"node_id", "exact_kwh", "limit_kwh"}

    if not isinstance(private, dict):
        raise TypeError("private must be a dictionary")

    if not required_fields.issubset(private):
        raise ValueError(f"private must contain {required_fields}")

    if not isinstance(salt, str) or not salt:
        raise ValueError("A non-empty secret salt is required")

    exact_kwh = private["exact_kwh"]
    limit_kwh = private["limit_kwh"]

    if (
        isinstance(exact_kwh, bool)
        or not isinstance(exact_kwh, int)
        or isinstance(limit_kwh, bool)
        or not isinstance(limit_kwh, int)
    ):
        raise TypeError("Energy values must be integers in kWh")

    if exact_kwh < 0 or limit_kwh < 0:
        raise ValueError("Energy values cannot be negative")

    if exact_kwh > limit_kwh:
        raise ValueError("Quota constraint failed")

    if not isinstance(private["node_id"], str) or not private["node_id"]:
        raise ValueError("node_id must be a non-empty string")

    canonical_data = json.dumps(
        private,
        sort_keys=True,
        separators=(",", ":"),
    )

    message = f"{canonical_data}|{salt}"

    return "0x" + hashlib.sha256(
        message.encode("utf-8")
    ).hexdigest()


def verify_commitment(
    witness: dict,
    salt: str,
    expected_hash: str,
) -> bool:
    """
    Recalculate the commitment and compare it with the expected hash.
    """
    try:
        calculated_hash = make_commitment(witness, salt)
        return hmac.compare_digest(
            calculated_hash.lower(),
            expected_hash.lower(),
        )
    except (TypeError, ValueError, AttributeError):
        return False


def anchor_settlement(
    commitment_hash: str,
    governorate: str,
    thread_id: str,
    allocated: int,
    max_quota: int,
) -> dict:
    """
    Send a real settlement transaction to the local Anvil contract.
    """

    if not isinstance(allocated, int) or isinstance(allocated, bool):
        raise TypeError("allocated must be an integer")

    if not isinstance(max_quota, int) or isinstance(max_quota, bool):
        raise TypeError("max_quota must be an integer")

    if allocated < 0 or max_quota < 0:
        raise ValueError("Energy values cannot be negative")

    if allocated > max_quota:
        raise ValueError("Quota constraint failed")

    if not governorate or not thread_id:
        raise ValueError("Governorate and thread ID are required")

    if (
        not isinstance(commitment_hash, str)
        or len(commitment_hash) != 66
        or not commitment_hash.startswith("0x")
    ):
        raise ValueError("Invalid commitment hash format")

    try:
        commitment_bytes = bytes.fromhex(commitment_hash[2:])
    except ValueError as exc:
        raise ValueError("Commitment hash must be hexadecimal") from exc

    rpc_url = (
        os.getenv("ANVIL_RPC_URL")
        or os.getenv("WEB3_RPC_URL")
        or "http://127.0.0.1:8545"
    )

    private_key = os.getenv("AGENT_PRIVATE_KEY")

    if not private_key:
        raise ValueError("AGENT_PRIVATE_KEY is missing from .env")

    if not ARTIFACT_PATH.exists():
        raise FileNotFoundError(
            f"Contract artifact not found: {ARTIFACT_PATH}"
        )

    with ARTIFACT_PATH.open("r", encoding="utf-8") as file:
        artifact = json.load(file)

    contract_address = (
        os.getenv("LEDGER_ADDRESS")
        or os.getenv("CONTRACT_ADDRESS")
        or artifact.get("contractAddress")
    )

    if not contract_address:
        raise ValueError("Contract address is missing")

    w3 = Web3(Web3.HTTPProvider(rpc_url))

    if not w3.is_connected():
        raise ConnectionError(
            f"Cannot connect to Anvil at {rpc_url}. No transaction was sent."
        )

    if w3.eth.chain_id != 31337:
        raise ValueError("This client is restricted to local Anvil, Chain ID 31337")

    contract_address = Web3.to_checksum_address(contract_address)

    if len(w3.eth.get_code(contract_address)) == 0:
        raise ValueError("No contract bytecode found at the configured address")

    account = w3.eth.account.from_key(private_key)

    contract = w3.eth.contract(
        address=contract_address,
        abi=artifact["abi"],
    )

    settlement_call = contract.functions.anchorZKSettlement(
        commitment_bytes,
        governorate,
        thread_id,
        allocated,
        max_quota,
    )

    transaction_nonce = w3.eth.get_transaction_count(
        account.address,
        "pending",
    )

    estimated_gas = settlement_call.estimate_gas({
        "from": account.address,
    })

    transaction = settlement_call.build_transaction({
        "from": account.address,
        "nonce": transaction_nonce,
        "chainId": w3.eth.chain_id,
        "gas": estimated_gas + estimated_gas // 5,
        "gasPrice": w3.eth.gas_price,
    })

    signed_transaction = account.sign_transaction(transaction)

    transaction_hash = w3.eth.send_raw_transaction(
        signed_transaction.raw_transaction
    )

    receipt = w3.eth.wait_for_transaction_receipt(transaction_hash)

    if receipt.status != 1:
        raise RuntimeError("The blockchain transaction failed")

    return {
        "commitment_hash": commitment_hash,
        "tx_hash": transaction_hash.hex(),
        "block_number": receipt.blockNumber,
        "status": "confirmed",
        "contract_address": contract_address,
        "network": "Local Anvil",
    }


if __name__ == "__main__":
    # Sample data for local testing only.
    private_witness = {
        "node_id": "DEMO-NODE-01",
        "exact_kwh": 3150,
        "limit_kwh": 4200,
    }

    secret_salt = secrets.token_hex(32)

    commitment = make_commitment(private_witness, secret_salt)

    print("Commitment created:", bool(commitment))
    print(
        "Private data verification:",
        verify_commitment(private_witness, secret_salt, commitment),
    )

    receipt = anchor_settlement(
        commitment_hash=commitment,
        governorate="Kasserine",
        thread_id="demo-thread-001",
        allocated=3150,
        max_quota=4200,
    )

    print("Settlement receipt:", receipt)
