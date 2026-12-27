const evidence = {
  "03": {
    "tests": {
      "node": 0,
      "python": 31
    },
    "folder": "03-smart-returns",
    "example": null
  },
  "05": {
    "tests": {
      "node": 0,
      "python": 19
    },
    "folder": "05-data-sync",
    "example": {
      "status": "SUCCESS",
      "pages_requested": 3,
      "records_seen": 6,
      "records_written": 4,
      "duplicates_skipped": 1,
      "invalid_records": 1,
      "retries": 1,
      "failures": 0,
      "error": null,
      "rejected": [
        {
          "page": 2,
          "row": 3,
          "reason": "invalid_record"
        }
      ]
    }
  },
  "06": {
    "tests": {
      "node": 0,
      "python": 25
    },
    "folder": "06-crm-router",
    "example": {
      "first": "BUFFERED_IN_DLQ",
      "while_pending": "BUFFERED_IN_DLQ",
      "retries": 1,
      "replay": "DUPLICATE_IGNORED",
      "receipts": 1
    }
  },
  "07": {
    "tests": {
      "node": 2,
      "python": 13
    },
    "folder": "07-lead-qualification",
    "example": {
      "decisions": [
        {
          "status": "QUALIFIED",
          "score": 100,
          "factors": {
            "budget": 35,
            "service_fit": 30,
            "timeline": 20,
            "domain_authority": 15
          }
        },
        {
          "status": "REJECTED_DUPLICATE",
          "score": null,
          "factors": null
        },
        {
          "status": "CONDITIONAL",
          "score": 60,
          "factors": {
            "budget": 15,
            "service_fit": 20,
            "timeline": 10,
            "domain_authority": 15
          }
        },
        {
          "status": "REJECTED_INVALID",
          "score": null,
          "factors": null
        }
      ],
      "pending": 2
    }
  },
  "08": {
    "tests": {
      "node": 2,
      "python": 9
    },
    "folder": "08-data-ingestion",
    "example": {
      "new": 5,
      "totals": {
        "USD": "2993.75"
      },
      "replay_writes": 0,
      "duplicates": 5
    }
  },
  "09": {
    "tests": {
      "node": 14,
      "python": 46
    },
    "folder": "09-wordpress-crm",
    "example": null
  },
  "10": {
    "tests": {
      "node": 6,
      "python": 17
    },
    "folder": "10-form-intake",
    "example": {
      "first": 200,
      "duplicate": true,
      "conflict": 409,
      "committed": 1
    }
  },
  "11": {
    "tests": {
      "node": 0,
      "python": 3
    },
    "folder": "11-crm-evidence",
    "example": [
      {
        "case": "accepted",
        "initial": "DELIVERED",
        "before_retry": 1,
        "rows": 1,
        "sheet_rows": 1,
        "attempts": 1,
        "status": "DELIVERED",
        "mirror": true
      },
      {
        "case": "offline",
        "initial": "PENDING",
        "before_retry": 0,
        "rows": 1,
        "sheet_rows": 1,
        "attempts": 2,
        "status": "DELIVERED",
        "mirror": true
      },
      {
        "case": "lost_ack",
        "initial": "PENDING",
        "before_retry": 1,
        "rows": 1,
        "sheet_rows": 1,
        "attempts": 2,
        "status": "DELIVERED",
        "mirror": true
      },
      {
        "case": "wrong_ack",
        "initial": "PENDING",
        "before_retry": 1,
        "rows": 1,
        "sheet_rows": 1,
        "attempts": 2,
        "status": "DELIVERED",
        "mirror": true
      }
    ]
  }
};
