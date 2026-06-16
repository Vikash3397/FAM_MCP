-- Download invoice BLOB(s) from FM_DOCUMENT_FILE.
-- agreement_id is derived from :agreement_name (DM_AGREEMENT); trans_id is
-- derived from FM_DOCUMENT_TRANS for the matching Actual / Send / Invoice
-- transaction in the given billing period (:bp_name).
SELECT f.blob_content, f.mime_type, f.file_name
  FROM FM_DOCUMENT_FILE f
  JOIN DM_AGREEMENT a
    ON a.agreement_id = f.agreement_id
  JOIN FM_DOCUMENT_TRANS t
    ON t.id           = f.trans_id
   AND t.agreement_id = f.agreement_id
   AND t.bp_name      = f.bp_name
 WHERE a.agreement_name       = :agreement_name
   AND f.bp_name              = :bp_name
   AND UPPER(f.type)          IN ('INV', 'INVOICE')
   AND UPPER(t.trans_type)    = 'ACTUAL'
   AND t.statement_direction  = 'S'
   AND UPPER(t.document_type) = 'INV'
