import json
import os
from pathlib import Path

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
    raise ConnectionError("Cannot connect to Anvil")

if w3.eth.chain_id != 31337:
    raise ValueError("This test must run on local Anvil")

contract = w3.eth.contract(
    address=Web3.to_checksum_address(artifact["contractAddress"]),
    abi=artifact["abi"],
)

account = w3.eth.accounts[0]

existing_hash = bytes.fromhex(
    "1f4760384599d6f4dc71b30e99c96829585a1b222f6cf386a4a742bb7ac7ba24"
)

print("TEST 1 — Quota violation")

try:
    contract.functions.anchorZKSettlement(
        bytes.fromhex("aa" * 32),
        "Kasserine",
        "test-quota",
        5000,
        4200,
    ).call({"from": account})

    print("FAILED: Contract accepted an invalid quota")

except ContractLogicError:
    print("PASSED: Contract rejected allocated energy above quota")


print("\nTEST 2 — Duplicate commitment")

try:
    contract.functions.anchorZKSettlement(
        existing_hash,
        "Kasserine",
        "test-duplicate",
        100,
        200,
    ).call({"from": account})

    print("FAILED: Contract accepted a duplicate commitment")

except ContractLogicError:
    print("PASSED: Contract rejected the duplicate commitment")