DECLARE
  inJobID       NUMBER;
  inJobName     VARCHAR2(80)  := 'MANAGE DOCUMENT';
  inJobProcess  VARCHAR2(180) := 'REQUEST_LOAD_DATA';

  l_return      BOOLEAN;
  v_error_msg   VARCHAR2(500);
  v_error_code  VARCHAR2(20);

  GB_LOG_ERROR  NUMBER := 2;
BEGIN
  -- :app_user replaces APEX V('APP_USER') so the block runs outside an APEX session.
  DM_JOBLOG.JOB_START('FM', inJobID, inJobName, inJobProcess, NULL, inJobProcess, NVL(:app_user, USER));

  FOR i IN (
        SELECT rowid AS row_id,
               trans              , document_status    ,
               agreement_id       , bp_name            ,
               document_number    , document_type      ,
               cash_flow          , statement_direction,
               trans_type
          FROM FM_DOCUMENT_TRANS_SELECTED_TMP
         WHERE created_by = :app_user AND status IS NULL
       )
  LOOP
    IF i.document_status IN ('A','G','C','T','N','J','S') THEN
      DELETE FROM FM_DOCUMENT_TRANS_SELECTED_TMP a WHERE a.rowid = i.row_id;
    ELSE
      UPDATE FM_DOCUMENT_TRANS_SELECTED_TMP a
         SET DOCUMENT_STATUS = 'R', STATUS = 'R', JOB_ID = inJobID
       WHERE a.rowid = i.row_id;
    END IF;

    COMMIT;
  END LOOP;

  l_return := dm_scheduler.add_job (
                  p_job_name            => 'LD_LOAD_DATA_' || inJobID
                , p_job_type            => 'STORED_PROCEDURE'
                , p_job_action          => 'FM_GUI_PROCESS.LOAD_DATA'
                , p_start_date          => CURRENT_TIMESTAMP
                , p_repeat_interval     => 'FREQ=YEARLY; interval=1; '
                , p_end_date            => NULL
                , p_enabled             => FALSE
                , p_number_of_arguments => 3
                , p_argument_values     => inJobID || ',' || :app_user || ',' || 'Y'
                , p_comments            => 'Load Data'
                , p_auto_drop           => TRUE
                );

  DM_JOBLOG.JOB_END_SUCCESS(inJobID, inJobName, inJobProcess, inJobProcess);

  COMMIT;

  :out_job_id := inJobID;
EXCEPTION
  WHEN OTHERS THEN
    v_error_code := SQLCODE;
    v_error_msg  := SUBSTR(SQLERRM, 1, 250);

    DM_JOBLOG.JOB_ERROR(inJobID, inJobName, inJobProcess, GB_LOG_ERROR,
        'Load process request for:' || :app_user, v_error_code, v_error_msg);

    :out_job_id := inJobID;
    RAISE;
END;
