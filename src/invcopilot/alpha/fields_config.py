"""Bloomberg Field Configurations for Alpha Metrics."""

METRIC_GROUPS = {
    "descriptors": [
        "SECURITY_NAME", 
        "GICS_SECTOR_NAME", 
        "CRNCY", 
        "CUR_MKT_CAP"
    ],
    "liquidity": [
        "PX_LAST", 
        "PX_VOLUME", 
        "EQY_TURNOVER"
    ],
    "value": [
        "PE_RATIO", 
        "PX_TO_BOOK_RATIO"
    ],
    "quality": [
        "RETURN_COM_EQY", 
        "OPER_MARGIN"
    ]
}
