-- ============================================================
-- Use Case 6: Cursor-based Outstanding Summary Report
-- Add this block to sql/schema.sql (after the views section)
-- ============================================================

DELIMITER $$

DROP PROCEDURE IF EXISTS sp_print_outstanding_summary $$

CREATE PROCEDURE sp_print_outstanding_summary()
BEGIN
    -- Variables to hold each fetched row
    DECLARE v_society      VARCHAR(120);
    DECLARE v_flat         VARCHAR(20);
    DECLARE v_resident     VARCHAR(120);
    DECLARE v_outstanding  DECIMAL(12,2);
    DECLARE v_done         INT DEFAULT 0;

    -- Cursor: selects households with outstanding > 0, ordered highest first
    DECLARE cur_outstanding CURSOR FOR
        SELECT society_name,
               flat_no,
               resident_name,
               outstanding
        FROM   v_outstanding
        WHERE  outstanding > 0
        ORDER  BY outstanding DESC;

    -- Handler: fires when FETCH finds no more rows; sets v_done = 1
    DECLARE CONTINUE HANDLER FOR NOT FOUND SET v_done = 1;

    -- Temporary table to accumulate results before returning
    DROP TEMPORARY TABLE IF EXISTS tmp_outstanding_report;
    CREATE TEMPORARY TABLE tmp_outstanding_report (
        society_name  VARCHAR(120),
        flat_no       VARCHAR(20),
        resident_name VARCHAR(120),
        outstanding   DECIMAL(12,2)
    );

    OPEN cur_outstanding;

    fetch_loop: LOOP
        FETCH cur_outstanding
        INTO  v_society, v_flat, v_resident, v_outstanding;

        -- Exit condition: handler set v_done when FETCH found no row
        IF v_done = 1 THEN
            LEAVE fetch_loop;
        END IF;

        -- Row-level processing: insert into temp table
        INSERT INTO tmp_outstanding_report
        VALUES (v_society, v_flat, v_resident, v_outstanding);
    END LOOP fetch_loop;

    CLOSE cur_outstanding;

    -- Return the full report as a result set
    SELECT * FROM tmp_outstanding_report;
END $$

DELIMITER ;

-- Quick test (run after seeding data):
-- CALL sp_print_outstanding_summary();
