"""Contributors: Ritej Ben Issa, Emna Ghanem, Aya Ben Ayed, Amina Ben Amor"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from solcx import compile_files, set_solc_version
from web3 import Web3


def main():
    load_dotenv()
    # 1. Read the local Anvil configuration.
    rpc_url = os.getenv("WEB3_RPC_URL", "http://127.0.0.1:8545")
    private_key = os.getenv("AGENT_PRIVATE_KEY")

    if not private_key:
        raise ValueError(
            "AGENT_PRIVATE_KEY is missing. Set it in your environment first."
        )

    # 2. Connect to Anvil.
    w3 = Web3(Web3.HTTPProvider(rpc_url))

    if not w3.is_connected():
        raise ConnectionError(f"Cannot connect to blockchain at {rpc_url}")

    chain_id = w3.eth.chain_id

    if chain_id != 31337:
        raise ValueError(
            f"Expected local Anvil chain ID 31337, received {chain_id}. "
            "Deployment stopped."
        )

    # 3. Compile the Solidity contract.
    set_solc_version("0.8.20")

    compiled = compile_files(
        ["contracts/TuniSovereignLedger.sol"],
        output_values=["abi", "bin"],
    )

    contract_data = compiled[
        "contracts/TuniSovereignLedger.sol:TuniSovereignLedger"
    ]

    abi = contract_data["abi"]
    bytecode = contract_data["bin"]

    # 4. Prepare the deployment account.
    account = w3.eth.account.from_key(private_key)
    nonce = w3.eth.get_transaction_count(account.address)

    print("Connected to Anvil")
    print("Chain ID:", chain_id)
    print("Deploying account:", account.address)

    # 5. Build and sign the deployment transaction.
    contract_factory = w3.eth.contract(abi=abi, bytecode=bytecode)

    transaction = contract_factory.constructor().build_transaction({
        "from": account.address,
        "nonce": nonce,
        "chainId": chain_id,
        "gas": 2_000_000,
        "gasPrice": w3.eth.gas_price,
    })

    signed_transaction = account.sign_transaction(transaction)

    # 6. Send the transaction and wait for confirmation.
    tx_hash = w3.eth.send_raw_transaction(
        signed_transaction.raw_transaction
    )

    receipt = w3.eth.wait_for_transaction_receipt(tx_hash)

    if receipt.status != 1:
        raise RuntimeError("Contract deployment transaction failed.")

    # 7. Save the ABI and deployment information.
    artifact_dir = Path("contracts/artifacts")
    artifact_dir.mkdir(parents=True, exist_ok=True)

    artifact = {
        "contractName": "TuniSovereignLedger",
        "contractAddress": receipt.contractAddress,
        "transactionHash": tx_hash.hex(),
        "blockNumber": receipt.blockNumber,
        "chainId": chain_id,
        "abi": abi,
        "bytecode": bytecode,
    }

    artifact_path = artifact_dir / "TuniSovereignLedger.json"

    artifact_path.write_text(
        json.dumps(artifact, indent=2),
        encoding="utf-8",
    )

    print("\nDeployment successful")
    print("Contract address:", receipt.contractAddress)
    print("Transaction hash:", tx_hash.hex())
    print("Block number:", receipt.blockNumber)
    print("Artifact saved:", artifact_path)


if __name__ == "__main__":
    main()
