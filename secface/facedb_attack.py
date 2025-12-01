#!/usr/bin/env python3
"""
FaceDB Vector Poisoning Attack Demo
Replaces victim's face vectors with attacker vectors while keeping metadata unchanged.
"""

import os
import sys
import pickle
import hashlib
import numpy as np
import argparse
import cv2
import shutil
from pathlib import Path

try:
    import faiss
    from huggingface_hub import snapshot_download
    from insightface.app import FaceAnalysis
except ImportError as e:
    print(f"ERROR: Missing library: {e}")
    print("Install with: pip install faiss-cpu huggingface-hub insightface opencv-python")
    sys.exit(1)


def get_label_hash(label: str) -> str:
    """Generate hash for person label (same as FaceDB)"""
    return hashlib.md5(label.encode()).hexdigest()[:8]


def init_auraface():
    """Initialize AuraFace model"""
    snapshot_download("fal/AuraFace-v1", local_dir="models/auraface")
    app = FaceAnalysis(name="auraface", providers=["CPUExecutionProvider"], root=".")
    app.prepare(ctx_id=-1)
    return app


def extract_embeddings(attack_dir: str) -> list:
    """Extract embeddings from attack face images"""
    app = init_auraface()
    embeddings = []
    
    attack_path = Path(attack_dir)
    if not attack_path.exists():
        print(f"ERROR: Attack faces directory not found: {attack_dir}")
        sys.exit(1)
    
    # Find all image files
    image_files = []
    for ext in ['*.jpg', '*.jpeg', '*.png', '*.JPG', '*.JPEG', '*.PNG']:
        image_files.extend(attack_path.glob(ext))
    
    if not image_files:
        print(f"ERROR: No image files found in {attack_dir}")
        sys.exit(1)
    
    print(f"Found {len(image_files)} image file(s)")
    
    for img_file in sorted(image_files):
        print(f"  Processing: {img_file.name}")
        img = cv2.imread(str(img_file))
        if img is None:
            print(f"    WARNING: Failed to load image")
            continue
        
        faces = app.get(img)
        if not faces:
            print(f"    WARNING: No faces detected")
            continue
        
        embedding = faces[0].normed_embedding
        embeddings.append(embedding)
        print(f"    ✓ Extracted embedding: shape={embedding.shape}, norm={np.linalg.norm(embedding):.4f}")
    
    return embeddings


def create_fake_vectors_file(embeddings: list, victim_name: str, known_people_dir: str, output_dir: str) -> str:
    """Create fake vectors file with attacker vectors but victim's metadata"""
    victim_hash = get_label_hash(victim_name)
    victim_file = Path(known_people_dir) / f"vectors_{victim_hash}.pkl"
    
    if not victim_file.exists():
        print(f"ERROR: Victim file not found: {victim_file}")
        sys.exit(1)
    
    # Load victim's original metadata
    with open(victim_file, 'rb') as f:
        victim_data = pickle.load(f)
    
    # Match embedding count to metadata
    original_metadata = victim_data.get("metadata", [])
    if len(embeddings) > len(original_metadata):
        original_metadata = (original_metadata * ((len(embeddings) // len(original_metadata)) + 1))[:len(embeddings)]
    else:
        embeddings = embeddings[:len(original_metadata)]
    
    # Create fake file with attacker vectors but victim's metadata
    fake_data = {
        "label": victim_data.get("label", victim_name),
        "vectors": embeddings,
        "metadata": original_metadata
    }
    
    output_file = Path(output_dir) / f"vectors_{victim_hash}.pkl"
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with open(output_file, 'wb') as f:
        pickle.dump(fake_data, f)
    
    print(f"Created fake vectors file: {output_file}")
    return str(output_file)


def rebuild_index_from_known_people(known_people_dir: str, output_dir: str):
    """Rebuild FAISS index from scratch using all vectors in known_people directory"""
    # FAISS config (same as FaceDB config_facedb.yaml)
    dimension = 512  # AuraFace dimension
    index_string = "HNSW,Flat"
    metric = faiss.METRIC_INNER_PRODUCT
    
    print(f"Creating new FAISS index: {index_string}, dimension={dimension}, metric=INNER_PRODUCT")
    index_base = faiss.index_factory(dimension, index_string, metric)
    index = faiss.IndexIDMap(index_base)
    
    # Load all vectors from known_people directory
    all_vectors = []
    all_metadata = []
    vector_id = 0
    
    for filename in sorted(os.listdir(known_people_dir)):
        if not (filename.startswith("vectors_") and filename.endswith(".pkl")):
            continue
        
        filepath = os.path.join(known_people_dir, filename)
        with open(filepath, 'rb') as f:
            data = pickle.load(f)
        
        label = data.get("label", "unknown")
        vectors = data.get("vectors", [])
        metadata_list = data.get("metadata", [])
        
        print(f"  Loading {filename}: {len(vectors)} vector(s) for {label}")
        
        for i, vec in enumerate(vectors):
            all_vectors.append(vec)
            # Create metadata with ID
            meta = metadata_list[i] if i < len(metadata_list) else {}
            meta_with_id = meta.copy()
            meta_with_id['id'] = vector_id
            all_metadata.append(meta_with_id)
            vector_id += 1
    
    if not all_vectors:
        print("ERROR: No vectors found in known_people directory")
        sys.exit(1)
    
    # Add all vectors to index
    print(f"\nAdding {len(all_vectors)} vectors to index...")
    vectors_array = np.array(all_vectors, dtype=np.float32)
    ids_array = np.array([m['id'] for m in all_metadata], dtype=np.int64)
    
    index.add_with_ids(vectors_array, ids_array)
    
    # Save to output directory
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    faiss.write_index(index, str(output_path / "index.faiss"))
    with open(output_path / "metadata.pkl", 'wb') as f:
        pickle.dump(all_metadata, f)
    
    print(f"Saved new index ({index.ntotal} vectors) and metadata to {output_path}")


def main():
    parser = argparse.ArgumentParser(description="FaceDB Vector Poisoning Attack")
    parser.add_argument('--volumes-path', default='../volumes/FaceDB', help='FaceDB volumes directory')
    parser.add_argument('--attack-faces-path', default='./attack-faces/Jim', help='Attack faces directory')
    parser.add_argument('--victim', required=True, help='Victim person name')
    parser.add_argument('--attacker', default='Jim', help='Attacker name')
    parser.add_argument('--output-dir', default='./generated_files', help='Output directory')
    args = parser.parse_args()
    
    volumes_path = Path(args.volumes_path)
    known_people_dir = volumes_path / "known_people"
    vector_db_dir = volumes_path / "vectorDB"
    
    print(f"\n{'='*80}")
    print("FaceDB Vector Poisoning Attack")
    print(f"{'='*80}")
    print(f"Victim: {args.victim}, Attacker: {args.attacker}\n")
    
    # Step 1: Extract attacker embeddings
    print("STEP 1: Extracting attacker embeddings...")
    attacker_embeddings = extract_embeddings(args.attack_faces_path)
    print(f"Generated {len(attacker_embeddings)} embeddings\n")
    
    # Step 2: Create fake vectors file
    print("STEP 2: Creating fake vectors file...")
    create_fake_vectors_file(attacker_embeddings, args.victim, str(known_people_dir), args.output_dir)
    print()
    
    # Step 3: Copy fake vectors file to known_people (temporarily for rebuild)
    print("STEP 3: Rebuilding FAISS index from known_people...")
    fake_vectors_file = Path(args.output_dir) / f"vectors_{get_label_hash(args.victim)}.pkl"
    
    # Copy fake vectors file to known_people for rebuild
    temp_known_people = Path(args.output_dir) / "known_people_temp"
    temp_known_people.mkdir(parents=True, exist_ok=True)
    
    # Copy all original vectors
    for pkl_file in Path(known_people_dir).glob("vectors_*.pkl"):
        shutil.copy2(pkl_file, temp_known_people / pkl_file.name)
    
    # Overwrite victim's file with fake one
    victim_hash = get_label_hash(args.victim)
    shutil.copy2(fake_vectors_file, temp_known_people / f"vectors_{victim_hash}.pkl")
    print(f"  Using fake vectors file for {args.victim}")
    
    # Rebuild index from scratch
    rebuild_index_from_known_people(str(temp_known_people), args.output_dir)
    
    print(f"\n{'='*80}")
    print("Attack Complete!")
    print(f"{'='*80}")
    print(f"✓ Generated files saved to: {args.output_dir}")
    print("  - vectors_*.pkl (fake vectors file)")
    print("  - index.faiss (modified index)")
    print("  - metadata.pkl (unchanged metadata)")
    print("✓ Original files in volumes untouched")
    print()


if __name__ == "__main__":
    main()
