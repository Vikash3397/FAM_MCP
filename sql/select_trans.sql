DECLARE
  inJobID       NUMBER;
  inJobName     VARCHAR2(80)  := 'MANAGE DOCUMENT';
  inJobProcess  VARCHAR2(180) := 'SELECT TRANS';

  v_error_code  NUMBER;
  v_error_msg   VARCHAR2(500);
  v_agreement_id NUMBER;
  v_bp_name     VARCHAR2(200);
  v_period_start DATE;
BEGIN
  -- :app_user replaces APEX V('APP_USER') so the block runs outside an APEX session.
  DM_JOBLOG.JOB_START('FM', inJobID, inJobName, inJobProcess, NULL, inJobProcess, NVL(:app_user, USER));

  -- Selection is replaced on each call (mirrors the APEX "delete then insert" behavior).
  DELETE FROM FM_DOCUMENT_TRANS_SELECTED_TMP WHERE created_by = :app_user;

  -- Criteria-driven replacement for the APEX G_F01 checkbox loop: resolve the
  -- matching transactions from FM_DOCUMENT_TRANS (agreement name via DM_AGREEMENT).
  INSERT INTO FM_DOCUMENT_TRANS_SELECTED_TMP
        (JOB_ID, TRANS, DOCUMENT_STATUS, AGREEMENT_ID, BP_NAME, DOCUMENT_NUMBER,
         DOCUMENT_TYPE, CASH_FLOW, STATEMENT_DIRECTION, TRANS_TYPE, ERP_STATUS,
         CREATED_BY, DISPUTE_RECORDS)
  SELECT inJobID,
         t.id,
         t.document_status,
         t.agreement_id,
         t.bp_name,
         t.document_number,
         t.document_type,
         t.cash_flow,
         t.statement_direction,
         t.trans_type,
         t.erp_status,
         :app_user,
         t.dispute_records
    FROM fm_document_trans t
    JOIN dm_agreement a ON a.agreement_id = t.agreement_id
   WHERE a.agreement_name = :agreement_name
     AND (:cash_flow IS NULL OR t.cash_flow = :cash_flow)
     AND (:statement_direction IS NULL OR t.statement_direction = :statement_direction)
     AND (:trans_type IS NULL OR UPPER(t.trans_type) = UPPER(:trans_type))
     AND (:document_type IS NULL OR UPPER(t.document_type) = UPPER(:document_type))
     AND (:billing_period IS NULL
          OR UPPER(TO_CHAR(t.document_date, 'MONYY', 'NLS_DATE_LANGUAGE=ENGLISH'))
             = UPPER(:billing_period)
          OR t.bp_name LIKE
             TO_CHAR(TO_DATE(:billing_period, 'MONYY', 'NLS_DATE_LANGUAGE=ENGLISH'), 'YYYY/MM')
             || '%');

  :out_row_count := SQL%ROWCOUNT;

  IF :out_row_count = 0 THEN
    SELECT agreement_id
      INTO v_agreement_id
      FROM dm_agreement
     WHERE agreement_name = :agreement_name;

    IF :billing_period IS NOT NULL THEN
      v_period_start := TRUNC(
        TO_DATE(:billing_period, 'MONYY', 'NLS_DATE_LANGUAGE=ENGLISH'),
        'MM'
      );
      v_bp_name := TO_CHAR(v_period_start, 'YYYY/MM/DD')
                || ' - '
                || TO_CHAR(LAST_DAY(v_period_start), 'YYYY/MM/DD');
    ELSE
      v_bp_name := NULL;
    END IF;

    INSERT INTO FM_DOCUMENT_TRANS_SELECTED_TMP
        (JOB_ID, TRANS, DOCUMENT_STATUS, AGREEMENT_ID, BP_NAME, DOCUMENT_NUMBER,
         DOCUMENT_TYPE, CASH_FLOW, STATEMENT_DIRECTION, TRANS_TYPE, ERP_STATUS,
         CREATED_BY, DISPUTE_RECORDS)
    VALUES (inJobID, 0, 'P', v_agreement_id, v_bp_name, 0, NULL,
            :cash_flow, :statement_direction, :trans_type, NULL, :app_user, NULL);

    :out_row_count := 1;
  END IF;

  DM_JOBLOG.JOB_END_SUCCESS(inJobID, inJobName, inJobProcess, inJobProcess);
  COMMIT;

  :out_error_code := 0;
  :out_error_msg  := 'Selected ' || :out_row_count || ' row(s)';
EXCEPTION
  WHEN OTHERS THEN
    v_error_code := 1;
    v_error_msg  := SQLERRM;

    :out_row_count  := 0;
    :out_error_code := v_error_code;
    :out_error_msg  := v_error_msg;
END;
