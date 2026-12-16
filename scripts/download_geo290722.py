#!/usr/bin/env python3
"""Aggregate the public GSE290722 author metadata by patient; no model training."""
from __future__ import annotations
import argparse,csv,gzip,hashlib,json,os,re,urllib.request
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from typing import Any
from barekat_cell_therapy.core.network import open_public_https

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/"data"/"real"/"GSE290722"
MATRIX_URL="https://ftp.ncbi.nlm.nih.gov/geo/series/GSE290nnn/GSE290722/matrix/GSE290722_series_matrix.txt.gz"
META_URL="https://ftp.ncbi.nlm.nih.gov/geo/series/GSE290nnn/GSE290722/suppl/GSE290722_metadata.csv.gz"
PUBLISHED={"LtR":13,"R":8,"NR":8}
LABELS={"LtR":"Long-term responder","R":"Relapsed","NR":"Non-responder","Unknown":"Unknown"}
EXCLUDED={"P13":"insufficient single-cell yield"}
SUBJECT=re.compile(r"\\b(P[0-9]{1,3})\\b",re.I)


def sha(path:Path)->str:
 h=hashlib.sha256()
 with path.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()


def acquire(url:str,path:Path,limit:int,force:bool)->dict[str,Any]:
 path.parent.mkdir(parents=True,exist_ok=True)
 if path.exists() and path.stat().st_size and not force:
  if path.stat().st_size>limit:raise ValueError("Existing source exceeds size limit")
  return {"bytes":path.stat().st_size,"sha256":sha(path)}
 tmp=path.with_suffix(path.suffix+".part"); req=urllib.request.Request(url,headers={"User-Agent":"CellForge-GEO-intake/1.0"})
 total=0
 try:
  with open_public_https(req,timeout=180) as r,tmp.open("wb") as out:
   while chunk:=r.read(1024*1024):
    total+=len(chunk)
    if total>limit:raise ValueError("Download exceeded source-size limit")
    out.write(chunk)
  if not total:raise ValueError("Empty public GEO source")
  os.replace(tmp,path)
 except Exception:
  tmp.unlink(missing_ok=True);raise
 return {"bytes":total,"sha256":sha(path)}


def parse_matrix(source:Path,out:Path)->dict[str,Any]:
 fields={}; seen=Counter(); used=0
 with gzip.open(source,"rt",encoding="utf-8-sig",newline="") as f:
  for line in f:
   used+=len(line.encode())
   if used>64*1024*1024:raise ValueError("Series Matrix decompressed-size limit exceeded")
   if line.startswith("!Sample_"):
    row=next(csv.reader([line.rstrip("\\r\\n")],delimiter="\\t"))
    if len(row)>1:
     seen[row[0]]+=1; key=row[0] if seen[row[0]]==1 else f"{row[0]}_{seen[row[0]]}"
     fields[key]=row[1:]
 gsm,titles=fields.get("!Sample_geo_accession"),fields.get("!Sample_title")
 if not gsm or not titles or len(gsm)!=len(titles):raise ValueError("Missing or misaligned GEO sample annotations")
 if len(gsm)!=len(set(gsm)):raise ValueError("Duplicate GEO sample accessions")
 rows=[]
 for a,t in zip(gsm,titles,strict=True):
  m=SUBJECT.search(t); low=t.lower()
  mod="TCR" if "tcr" in low else "RNA" if "rna" in low else "UNRESOLVED"
  tp=next((v for k,v in [("leukapheresis","baseline"),("4wk post-car t","week_4"),("6mo post-car t","month_6"),("12mo post-car t","month_12")] if k in low),"UNRESOLVED")
  rows.append({"geo_accession":a,"sample_title":t,"participant_alias":m.group(1).upper() if m else "","modality":mod,"timepoint":tp})
 out.parent.mkdir(parents=True,exist_ok=True);tmp=out.with_suffix(".part")
 with tmp.open("w",encoding="utf-8",newline="") as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 os.replace(tmp,out)
 aliases=[r["participant_alias"] for r in rows if r["participant_alias"]]
 return {"filename":out.name,"bytes":out.stat().st_size,"sha256":sha(out),"sample_count":len(rows),"unique_participant_aliases":len(set(aliases)),"missing_participant_aliases":sum(not r["participant_alias"] for r in rows),"modalities":dict(Counter(r["modality"] for r in rows)),"timepoints":dict(Counter(r["timepoint"] for r in rows))}


def parse_author_metadata(source:Path,out:Path)->dict[str,Any]:
 patients={};seen=set();cell_labels=Counter();major=Counter();n=0
 required={"cell.id","participant_id","response","timepoint_final"}
 with gzip.open(source,"rt",encoding="utf-8-sig",newline="") as f:
  reader=csv.reader(f,delimiter=" ",quotechar='"',skipinitialspace=True);head=next(reader,None)
  while head and not any(x.strip() for x in head):head=next(reader,None)
  if not head:raise ValueError("Empty author metadata")
  cols=[x.strip().lower() for x in head];missing=required-set(cols)
  if missing:raise ValueError(f"Missing GSE290722 columns: {sorted(missing)}")
  idx={x:cols.index(x) for x in required}; mi=cols.index("major_alias") if "major_alias" in cols else None
  for row in reader:
   if not row or not any(x.strip() for x in row):continue
   n+=1
   if n>30_000_000:raise ValueError("Per-cell metadata row limit exceeded")
   if len(row)!=len(head):raise ValueError(f"Invalid metadata row width at row {n}")
   cell=row[idx["cell.id"]].strip();pid=row[idx["participant_id"]].strip();raw=row[idx["response"]].strip()
   if not cell or not pid:raise ValueError("Missing Cell.id or participant_id")
   if cell in seen:raise ValueError(f"Duplicate Cell.id: {cell}")
   seen.add(cell)
   code=raw if raw in LABELS else "Unknown" if raw.lower() in {"","na","nan","unk","unknown"} else "UNRECOGNIZED"
   tp0=row[idx["timepoint_final"]].strip().lower()
   tp=next((v for k,v in [("leukapheresis","baseline"),("baseline","baseline"),("4wk","week_4"),("6mo","month_6"),("12mo","month_12")] if k in tp0),re.sub(r"\\s+","_",tp0) or "UNRESOLVED")
   cell_labels[code]+=1
   if mi is not None:major[row[mi].strip() or "UNASSIGNED"]+=1
   p=patients.setdefault(pid,{"labels":set(),"times":Counter(),"cells":0,"baseline":0})
   p["labels"].add(code);p["times"][tp]+=1;p["cells"]+=1
   if tp=="baseline":p["baseline"]+=1
 if not n:raise ValueError("Author metadata has no cell rows")
 conflict=sorted(k for k,v in patients.items() if len(v["labels"])!=1)
 if conflict:raise ValueError("Multiple response labels for participant(s): "+", ".join(conflict[:10]))
 rows=[];labels=Counter()
 for pid,p in sorted(patients.items()):
  code=next(iter(p["labels"]));labels[code]+=1
  rows.append({"participant_id":pid,"response_code":code,"response_label":LABELS.get(code,"UNRECOGNIZED"),"source_exclusion":EXCLUDED.get(pid,""),"cell_count":p["cells"],"timepoints":";".join(f"{k}:{v}" for k,v in sorted(p["times"].items())),"baseline_cell_count":p["baseline"]})
 out.parent.mkdir(parents=True,exist_ok=True);tmp=out.with_suffix(".part")
 with tmp.open("w",encoding="utf-8",newline="") as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
 os.replace(tmp,out);obs={k:labels.get(k,0) for k in PUBLISHED}
 return {"filename":out.name,"bytes":out.stat().st_size,"sha256":sha(out),"per_cell_rows":n,"unique_cell_ids":len(seen),"unique_participants":len(patients),"patient_response_counts":dict(labels),"expected_outcome_counts":PUBLISHED,"observed_outcome_counts":obs,"published_outcome_counts_match":obs==PUBLISHED,"source_excluded_patients":EXCLUDED,"participants_with_baseline_cells":sum(x["baseline_cell_count"]>0 for x in rows),"response_cell_counts":dict(cell_labels),"major_alias_cell_counts":dict(major),"response_code_map":LABELS,"critical_semantics":"R=Relapsed; never interpret R as Responder","unit_of_independence":"participant_id; cells are not independent patients"}


def main()->int:
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output-dir",type=Path,default=DEFAULT);p.add_argument("--force",action="store_true");a=p.parse_args()
 out=a.output_dir;out.mkdir(parents=True,exist_ok=True);sources={}
 for role,(name,url,limit) in {"series_matrix":(FILES["series_matrix"]),"author_metadata":(FILES["author_metadata"])}.items():
  path=out/name;meta=acquire(url,path,limit,a.force);sources[role]={"filename":name,"source_url":url,**meta}
 matrix=parse_matrix(out/FILES["series_matrix"][0],out/"GSE290722_sample_manifest.csv")
 patient=parse_author_metadata(out/FILES["author_metadata"][0],out/"GSE290722_patient_manifest.csv")
 readiness="BLOCKED_PUBLISHED_OUTCOME_COUNTS_MISMATCH" if not patient["published_outcome_counts_match"] else "PENDING_PATIENT_IDENTITY_AND_FEATURE_HARMONISATION"
 report={"schema_version":1,"accession":"GSE290722","study_title":"Durable response to CAR T is associated with elevated activation and clonotypic expansion of the cytotoxic native T cell repertoire","publication_doi":"10.1038/s41467-025-59904-x","source":"NCBI GEO author-supplied processed metadata","acquired_at_utc":datetime.now(timezone.utc).isoformat(),"source_files":sources,"series_matrix":matrix,"patient_level_manifest":patient,"published_cohort":{"enrolled_patients":32,"outcome_consent_patients":29,"outcome_counts":PUBLISHED,"source_exclusions":EXCLUDED,"doublet_cells_removed_by_authors":10677},"independence_and_compatibility":{"relative_to_GSE267097":"Distinct published study/source centre; patient-level cross-study overlap is not yet assessed.","assay_compatibility":"Longitudinal PBMC single-cell RNA/TCR; not plasma cfRNA and not direct validation of GSE325315.","permitted_next_step":"Baseline-only participant-level PBMC feature/signature transfer after patient, endpoint and feature harmonisation."},"readiness":readiness,"model_training":"NOT_PERFORMED","external_validation":"NOT_PERFORMED","clinical_use":False,"production_promotion":"BLOCKED","response_code_map":LABELS,"prohibited_misinterpretation":"R means Relapsed, not Responder."}
 (out/"GSE290722_intake_report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n",encoding="utf-8")
 registry_path=ROOT/"data"/"real"/"candidate_studies.json";reg=json.loads(registry_path.read_text(encoding="utf-8"));c=next(x for x in reg["candidates"] if x["accession"]=="GSE290722")
 c["metadata_in_repository"]=False;c["metadata_sample_mapping_review"]=readiness;c["cohort_design"]["observed_metadata_participants"]=patient["unique_participants"];c["cohort_design"]["observed_outcome_label_counts"]=patient["patient_response_counts"];c["status"]=readiness.lower()
 registry_path.write_text(json.dumps(reg,indent=2,sort_keys=True)+"\n",encoding="utf-8")
 print(json.dumps(report,indent=2,sort_keys=True));return 0


if __name__=="__main__": raise SystemExit(main())
