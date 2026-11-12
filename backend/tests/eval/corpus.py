"""Evaluation corpus definition and population for Day 17 RAG evaluation."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tests.eval.conftest import EvalEnvironment


CORPUS_SOURCES = {
    "nebuladb_architecture": {
        "filename": "nebuladb_architecture.pdf",
        "page_chunks": [
            (
                1,
                "NebulaDB Storage Architecture: NebulaDB uses a two-tier Log-Structured "
                "Merge-tree storage layout called NovaTree. All inbound write operations "
                "are first appended to an append-only Write-Ahead Log (WAL) on dedicated "
                "NVMe storage with synchronous replication across three availability zones. "
                "The WAL guarantees zero data loss on node crashes before writes reach the "
                "in-memory write buffer.",
            ),
            (
                1,
                "NovaTree MemTable and Compaction: Incoming writes reside in active "
                "MemTables. The default MemTable size threshold is 128 MB before being "
                "converted to immutable MemTables and flushed to disk as Level 0 SSTables. "
                "NovaTree employs Tiered compaction for Level 0 through Level 1 to accommodate "
                "heavy write bursts, while Level 2 and higher use Leveled compaction to "
                "minimize read amplification.",
            ),
            (
                2,
                "Starlight Consensus Protocol: Distributed replication in NebulaDB is "
                "coordinated by the Starlight Consensus engine, an optimized Raft implementation. "
                "The leader election timeout is 250 milliseconds with randomized jitter up "
                "to 100 milliseconds to avoid split-vote storms. Follower heartbeat intervals "
                "are configured at 50 milliseconds to detect network partitions rapidly.",
            ),
            (
                2,
                "Quorum and Split-Brain Protection: Starlight Consensus enforces strict "
                "majority quorum requiring (N/2) + 1 active nodes for all commit operations. "
                "In the event of a network partition, isolated minority partitions cannot "
                "elect a new leader and will reject all write requests with Error 503 "
                "QuorumUnavailable to prevent split-brain state.",
            ),
            (
                3,
                "Vectorized Query Execution Engine: NebulaDB features an analytical and "
                "hybrid transactional execution pipeline powered by vectorized SIMD operations "
                "using the Apache Arrow in-memory column format. Columnar filters and aggregations "
                "achieve zero-copy scans. The maximum query timeout is 30 seconds before queries "
                "are canceled with QueryTimeoutException.",
            ),
            (
                3,
                "Vector Search and Secondary Indexing: High-dimensional vector embeddings "
                "are indexed using a Hierarchical Navigable Small World (HNSW) graph index. "
                "Vector search uses cosine distance with maximum outgoing connections M=32 "
                "and search exploration factor efSearch=64. Secondary scalar indexes are "
                "maintained as range-partitioned distributed B-link trees.",
            ),
        ],
    },
    "nebuladb_operations": {
        "filename": "nebuladb_operations.pdf",
        "page_chunks": [
            (
                1,
                "Automated Backup and Snapshot Retention: NebulaDB takes hourly incremental "
                "point-in-time snapshots of SSTable metadata and WAL deltas to S3-compatible "
                "object storage. The backup retention policy retains hourly snapshots for 30 "
                "days and monthly aggregated snapshots for 365 days. Snapshots are encrypted "
                "before transfer using cluster KMS keys.",
            ),
            (
                1,
                "Disaster Recovery and Restoration: Fast disaster recovery uses snapshot "
                "hydration with parallel chunk downloading across 8 concurrent streams. The "
                "disaster recovery service guarantees a maximum Recovery Time Objective (RTO) "
                "of 15 minutes and a maximum Recovery Point Objective (RPO) of 5 minutes "
                "during unrecoverable zone loss.",
            ),
            (
                2,
                "Data Encryption and Key Rotation: Data at rest across all SSTables and WAL "
                "segments is encrypted using AES-256-GCM with hardware acceleration via Intel "
                "AES-NI instructions. Data encryption keys (DEKs) are rotated automatically "
                "every 90 days, while Key Encryption Keys (KEKs) reside in an external HSM or Vault instance.",
            ),
            (
                2,
                "Network Security and Audit Logging: Internal cluster inter-node traffic "
                "operates strictly on TCP port 9443 enforcing TLS 1.3 mutual authentication "
                "(mTLS) with X.509 certificates. External client queries connect on port 8443. "
                "All DDL schema changes and administrative permission updates are logged to "
                "/var/log/nebuladb/audit.json.",
            ),
        ],
    },
}

CORPUS_NOTES = {
    "note_cluster_deployment": {
        "title": "Production Cluster Deployment Checklist",
        "content": (
            "Minimum deployment for development is 3 nodes, but production clusters "
            "require a minimum of 5 nodes for high availability across fault domains. "
            "Each node requires at least 16 vCPUs, 64 GB RAM, and a dedicated 500 GB "
            "NVMe volume for data and WAL directories. Ensure TCP port 9443 is open for "
            "internal Starlight consensus and port 8443 is open for client applications. "
            "Set the cluster name using NEBULA_CLUSTER_NAME."
        ),
    },
    "note_compaction_tuning": {
        "title": "Compaction Tuning & Incident Playbook",
        "content": (
            "During heavy sustained write spikes, Level 0 SSTable compaction lag can "
            "trigger write stalls and increased disk usage. When Level 0 SSTable count "
            "exceeds 20 files, execute the manual compaction command: nebuladb-admin "
            "compact --force-l0 to trigger immediate background Tiered compaction. If "
            "continuous write throughput exceeds 50,000 IOPS, increase the MemTable "
            "threshold from the default 128 MB to 256 MB using NEBULA_MEMTABLE_SIZE=256MB "
            "to reduce write amplification."
        ),
    },
    "note_user_access_policy": {
        "title": "Role-Based Access Control and Service Accounts",
        "content": (
            "NebulaDB enforces four distinct RBAC role tiers: ClusterAdmin for cluster "
            "topology and node management, SchemaAdmin for DDL operations, DataWriter for "
            "CRUD mutations, and DataReader for read-only analytics. Application services "
            "must authenticate using scoped service account API tokens with a strict "
            "24-hour expiration window. For emergency break-glass administrative access, "
            "the emergency-root certificate is stored in Vault with multi-party approval required."
        ),
    },
}


def populate_eval_corpus(eval_env: "EvalEnvironment") -> "EvalEnvironment":
    """Index all evaluation sources and notes into the isolated eval environment."""
    for source_key, source_data in CORPUS_SOURCES.items():
        eval_env.add_source_chunks(
            key=source_key,
            filename=source_data["filename"],
            page_chunks=source_data["page_chunks"],
        )

    for note_key, note_data in CORPUS_NOTES.items():
        eval_env.add_note(
            key=note_key,
            title=note_data["title"],
            content=note_data["content"],
        )

    return eval_env
