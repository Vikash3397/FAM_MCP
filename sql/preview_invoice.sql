-- Regenerate a fresh "Preview" document for the single matching transaction on
-- the given agreement and return its BLOB via a REF CURSOR. When multiple
-- transactions are selected for the same agreement, the open (non-finalized)
-- row is preferred. Only the file row created by this run is returned.
DECLARE
  inJobID        NUMBER;
  inJobName      VARCHAR2(80)  := 'GENERATE DOCUMENT';
  inJobProcess   VARCHAR2(180) := 'MCP PREVIEW DOCUMENT';
  v_trans_id     NUMBER;
  v_max_file_id  NUMBER;
  v_error_msg    VARCHAR2(4000);
  v_error_code   VARCHAR2(50);
  GB_LOG_DEBUG   NUMBER := 128;
  GB_LOG_ERROR   NUMBER := 2;
BEGIN
  DM_JOBLOG.JOB_START('FM', inJobID, inJobName, inJobProcess, NULL, inJobProcess, NVL(:app_user, USER));

  -- Resolve one transaction for the agreement from the current selection.
  BEGIN
    SELECT t.id
      INTO v_trans_id
      FROM fm_document_trans t
      JOIN dm_agreement a
        ON a.agreement_id = t.agreement_id
      JOIN fm_document_trans_selected_tmp s
        ON s.trans = t.id
       AND s.created_by = :app_user
       AND s.trans > 0
     WHERE a.agreement_name = :agreement_name
     ORDER BY CASE
                WHEN t.document_status IN ('A', 'G', 'O') THEN 1
                ELSE 0
              END,
              t.id DESC
     FETCH FIRST 1 ROW ONLY;
  EXCEPTION
    WHEN NO_DATA_FOUND THEN
      :out_error_code := 1;
      :out_error_msg  := 'No transaction selected for agreement ' || :agreement_name;
      RETURN;
  END;

  SELECT NVL(MAX(f.id), 0)
    INTO v_max_file_id
    FROM fm_document_file f
   WHERE f.trans_id = v_trans_id;

  BEGIN
    DM_JOBLOG.JOB_LOG(inJobID, inJobName, inJobProcess, GB_LOG_DEBUG,
        'Preview trans_id: ' || v_trans_id);
    FM_DOCUMENT_PKG.PROC_GENERATE_DOCUMENT(inJobID, 'Preview', v_trans_id);
  EXCEPTION
    WHEN OTHERS THEN
      DM_JOBLOG.JOB_ERROR(inJobID, inJobName, inJobProcess, GB_LOG_ERROR,
          'Preview Document trans ' || v_trans_id, SQLCODE, SUBSTR(SQLERRM, 1, 250));
      RAISE;
  END;

  COMMIT;

  OPEN :out_cursor FOR
    SELECT f.blob_content, f.mime_type, f.file_name, f.trans_id
      FROM fm_document_file f
     WHERE f.trans_id = v_trans_id
       AND f.id > v_max_file_id;

  DM_JOBLOG.JOB_END_SUCCESS(inJobID, inJobName, inJobProcess, inJobProcess);

  :out_error_code := 0;
  :out_error_msg  := NULL;
EXCEPTION
  WHEN OTHERS THEN
    v_error_code := SQLCODE;
    v_error_msg  := SUBSTR(SQLERRM, 1, 250);

    DM_JOBLOG.JOB_ERROR(inJobID, inJobName, inJobProcess, GB_LOG_ERROR,
        'Preview Document ' || :app_user, v_error_code, v_error_msg);

    :out_error_code := 1;
    :out_error_msg  := v_error_msg;
END;
