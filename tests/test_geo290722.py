from __future__ import annotations
import csv,gzip
import pytest
from scripts.download_geo290722 import parse_author_metadata


def _write(path,rows):
 with gzip.open(path,"wt",encoding="utf-8",newline="") as f:
  w=csv.writer(f,delimiter=" ",quotechar='"',lineterminator="\n")
  w.writerow(["Cell.id","participant_id","Response","TimePoint_Final","Major_Alias"]);w.writerows(rows)


def test_cells_group_by_participant_and_r_is_relapsed(tmp_path):
 src=tmp_path/"m.gz";out=tmp_path/"p.csv"
 _write(src,[["C1","P1","LtR","Leukapheresis","CD8 T cells"],["C2","P1","LtR","4wk post-CAR T","CD8 T cells"],["C3","P2","R","Leukapheresis","Monocytes"],["C4","P2","R","4wk post-CAR T","Monocytes"],["C5","P3","NR","Leukapheresis","CD4 T cells"]])
 report=parse_author_metadata(src,out)
 assert report["unique_participants"]==3
 assert report["patient_response_counts"]=={"LtR":1,"R":1,"NR":1}
 assert report["critical_semantics"]=="R=Relapsed; never interpret R as Responder"
 with out.open(encoding="utf-8",newline="") as f: rows=list(csv.DictReader(f))
 assert len(rows)==3
 assert next(x for x in rows if x["participant_id"]=="P2")["response_label"]=="Relapsed"


def test_conflicting_per_patient_response_codes_fail(tmp_path):
 src=tmp_path/"m.gz";_write(src,[["C1","P1","LtR","Leukapheresis","CD8"],["C2","P1","NR","4wk","CD8"]])
 with pytest.raises(ValueError,match="Multiple response labels"):parse_author_metadata(src,tmp_path/"p.csv")


def test_duplicate_cell_ids_fail(tmp_path):
 src=tmp_path/"m.gz";_write(src,[["C1","P1","LtR","Leukapheresis","CD8"],["C1","P2","R","Leukapheresis","CD4"]])
 with pytest.raises(ValueError,match="Duplicate"):parse_author_metadata(src,tmp_path/"p.csv")


def test_required_columns_fail_closed(tmp_path):
 src=tmp_path/"m.gz"
 with gzip.open(src,"wt",encoding="utf-8") as f:f.write("Cell.id participant_id Response\nC1 P1 LtR\n")
 with pytest.raises(ValueError,match="Missing GSE290722"):parse_author_metadata(src,tmp_path/"p.csv")
