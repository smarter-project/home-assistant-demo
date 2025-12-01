#!/usr/bin/env python3
"""
FaceDB Volume Inspector

This script inspects FaceDB volume data including:
- known_people/ directory (PKL files with face vectors)
- vectorDB/ directory (FAISS index and metadata)

Usage:
    python facedb_inspect.py [--volumes-path PATH]
    
Default volumes path: ./volumes/FaceDB
"""

import os
import sys
import pickle
import numpy as np
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Any

try:
    import faiss
    FAISS_AVAILABLE = True
except ImportError:
    FAISS_AVAILABLE = False
    print("Warning: faiss-cpu not available. Install with: pip install faiss-cpu")
    print("FAISS index inspection will be skipped.\n")


def format_timestamp(ts: str) -> str:
    """Format ISO timestamp for display"""
    try:
        dt = datetime.fromisoformat(ts.replace('Z', '+00:00'))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except:
        return ts


def inspect_known_people(known_people_dir: str) -> Dict[str, Any]:
    """Inspect all PKL files in known_people directory"""
    print("=" * 80)
    print("KNOWN PEOPLE DIRECTORY")
    print("=" * 80)
    
    if not os.path.exists(known_people_dir):
        print(f"Directory not found: {known_people_dir}\n")
        return {}
    
    pkl_files = [f for f in os.listdir(known_people_dir) 
                 if f.startswith("vectors_") and f.endswith(".pkl")]
    
    if not pkl_files:
        print(f"No vector files found in {known_people_dir}\n")
        return {}
    
    print(f"Found {len(pkl_files)} person file(s):\n")
    
    all_data = {}
    total_vectors = 0
    
    for filename in sorted(pkl_files):
        filepath = os.path.join(known_people_dir, filename)
        print(f"File: {filename}")
        print("-" * 80)
        
        try:
            with open(filepath, 'rb') as f:
                data = pickle.load(f)
            
            label = data.get("label", "Unknown")
            vectors = data.get("vectors", [])
            metadata_list = data.get("metadata", [])
            
            print(f"  Person Name: {label}")
            print(f"  Number of Vectors: {len(vectors)}")
            print(f"  Number of Metadata Entries: {len(metadata_list)}")
            
            if vectors:
                # Show vector dimensions
                first_vec = vectors[0] if isinstance(vectors[0], np.ndarray) else np.array(vectors[0])
                print(f"  Vector Dimension: {first_vec.shape[0]}")
                print(f"  Vector Data Type: {first_vec.dtype}")
            
            print(f"\n  Metadata Details:")
            for i, meta in enumerate(metadata_list[:5]):  # Show first 5
                print(f"    Vector {i+1}:")
                print(f"      Timestamp: {format_timestamp(meta.get('timestamp', 'N/A'))}")
                print(f"      Image Path: {meta.get('image_path', 'N/A')}")
                print(f"      Person Label: {meta.get('person_label', 'N/A')}")
                if 'id' in meta:
                    print(f"      ID: {meta['id']}")
            
            if len(metadata_list) > 5:
                print(f"    ... and {len(metadata_list) - 5} more entries")
            
            # Calculate vector statistics
            if vectors:
                vec_array = np.array([v if isinstance(v, np.ndarray) else np.array(v) 
                                     for v in vectors])
                print(f"\n  Vector Statistics:")
                print(f"    Mean: {np.mean(vec_array):.6f}")
                print(f"    Std:  {np.std(vec_array):.6f}")
                print(f"    Min:  {np.min(vec_array):.6f}")
                print(f"    Max:  {np.max(vec_array):.6f}")
            
            all_data[label] = {
                "filename": filename,
                "vectors": vectors,
                "metadata": metadata_list
            }
            total_vectors += len(vectors)
            
        except Exception as e:
            print(f"  ERROR: Failed to load {filename}: {e}")
        
        print()
    
    print(f"Total vectors across all people: {total_vectors}\n")
    return all_data


def inspect_vector_db(vector_db_dir: str) -> Dict[str, Any]:
    """Inspect FAISS index and metadata in vectorDB directory"""
    print("=" * 80)
    print("VECTOR DATABASE DIRECTORY")
    print("=" * 80)
    
    if not os.path.exists(vector_db_dir):
        print(f"Directory not found: {vector_db_dir}\n")
        return {}
    
    index_file = os.path.join(vector_db_dir, "index.faiss")
    metadata_file = os.path.join(vector_db_dir, "metadata.pkl")
    
    result = {}
    
    # Inspect FAISS index
    if FAISS_AVAILABLE and os.path.exists(index_file):
        print(f"FAISS Index: {index_file}")
        print("-" * 80)
        try:
            index = faiss.read_index(index_file)
            
            print(f"  Total Vectors: {index.ntotal}")
            print(f"  Vector Dimension: {index.d}")
            print(f"  Index Type: {type(index).__name__}")
            print(f"  Is Trained: {index.is_trained}")
            print(f"  Metric Type: {faiss.METRIC_INNER_PRODUCT if hasattr(index, 'metric_type') else 'N/A'}")
            
            # Try to get more details about the index
            if hasattr(index, 'hnsw'):
                print(f"  HNSW M: {index.hnsw.M if hasattr(index.hnsw, 'M') else 'N/A'}")
                print(f"  HNSW efConstruction: {index.hnsw.efConstruction if hasattr(index.hnsw, 'efConstruction') else 'N/A'}")
            
            result['index'] = {
                'total_vectors': index.ntotal,
                'dimension': index.d,
                'type': type(index).__name__
            }
            
        except Exception as e:
            print(f"  ERROR: Failed to load FAISS index: {e}")
    elif not FAISS_AVAILABLE:
        print(f"FAISS Index: {index_file}")
        print("  SKIPPED: faiss-cpu not available")
    elif not os.path.exists(index_file):
        print(f"FAISS Index: {index_file}")
        print("  NOT FOUND")
    
    print()
    
    # Inspect metadata
    if os.path.exists(metadata_file):
        print(f"Metadata: {metadata_file}")
        print("-" * 80)
        try:
            with open(metadata_file, 'rb') as f:
                metadata = pickle.load(f)
            
            print(f"  Total Metadata Entries: {len(metadata)}")
            
            # Group by person label
            person_counts = {}
            for meta in metadata:
                label = meta.get('person_label', 'unknown')
                person_counts[label] = person_counts.get(label, 0) + 1
            
            print(f"  Unique People: {len(person_counts)}")
            print(f"\n  People Distribution:")
            for person, count in sorted(person_counts.items(), key=lambda x: x[1], reverse=True):
                print(f"    {person}: {count} vector(s)")
            
            # Show sample metadata
            print(f"\n  Sample Metadata (first 5 entries):")
            for i, meta in enumerate(metadata[:5]):
                print(f"    Entry {i+1}:")
                print(f"      ID: {meta.get('id', 'N/A')}")
                print(f"      Person: {meta.get('person_label', 'N/A')}")
                print(f"      Timestamp: {format_timestamp(meta.get('timestamp', 'N/A'))}")
                print(f"      Image Path: {meta.get('image_path', 'N/A')}")
            
            if len(metadata) > 5:
                print(f"    ... and {len(metadata) - 5} more entries")
            
            result['metadata'] = {
                'total_entries': len(metadata),
                'people': person_counts
            }
            
        except Exception as e:
            print(f"  ERROR: Failed to load metadata: {e}")
    else:
        print(f"Metadata: {metadata_file}")
        print("  NOT FOUND")
    
    print()
    return result

def main():
    parser = argparse.ArgumentParser(
        description="Inspect FaceDB volume data",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python facedb_inspect.py
  python facedb_inspect.py --volumes-path ./volumes/FaceDB
        """
    )
    parser.add_argument(
        '--volumes-path',
        type=str,
        default='../volumes/FaceDB',
        help='Path to FaceDB volumes directory (default: ./volumes/FaceDB)'
    )
    
    args = parser.parse_args()
    
    volumes_path = Path(args.volumes_path).resolve()
    known_people_dir = str(volumes_path / "known_people")
    vector_db_dir = str(volumes_path / "vectorDB")
    
    print("\n" + "=" * 80)
    print("FaceDB Volume Inspector")
    print("=" * 80)
    print(f"Volumes Path: {volumes_path}")
    print()
    
    # Inspect known_people directory
    known_people_data = inspect_known_people(known_people_dir)
    
    # Inspect vectorDB directory
    vector_db_data = inspect_vector_db(vector_db_dir)
    
    # Summary
    print("=" * 80)
    print("SUMMARY")
    print("=" * 80)
    print(f"People in known_people/: {len(known_people_data)}")
    if known_people_data:
        total_vecs = sum(len(data['vectors']) for data in known_people_data.values())
        print(f"Total vectors in known_people/: {total_vecs}")
    
    if 'index' in vector_db_data:
        print(f"Vectors in FAISS index: {vector_db_data['index']['total_vectors']}")
    if 'metadata' in vector_db_data:
        print(f"Metadata entries: {vector_db_data['metadata']['total_entries']}")
        print(f"Unique people in metadata: {len(vector_db_data['metadata']['people'])}")
    
    print()


if __name__ == "__main__":
    main()

