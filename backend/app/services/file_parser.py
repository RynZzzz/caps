import pandas as pd
import json
import io
from fastapi import HTTPException
from openpyxl import load_workbook
def read_csv(file_content: bytes) -> pd.DataFrame:
    """Read CSV file with encoding fallback"""
    try:
        return pd.read_csv(io.BytesIO(file_content))
    except UnicodeDecodeError:
        return pd.read_csv(io.BytesIO(file_content), encoding='latin-1')
    except pd.errors.ParserError:
        return pd.read_csv(io.BytesIO(file_content), sep=None, engine='python')

def read_excel(file_content: bytes) -> pd.DataFrame:
    """Read Excel file (xlsx, xls)"""
    try:
        return pd.read_excel(io.BytesIO(file_content), engine='openpyxl')
    except Exception as e:
        # Try with xlrd for older .xls files
        try:
            return pd.read_excel(io.BytesIO(file_content), engine='xlrd')
        except:
            raise Exception(f"Failed to read Excel file: {str(e)}")

def get_merge_ranges(file_content: bytes) -> list[str]:
    """Check if Excel file has merged cells using metadata only"""
    try:
        # We use 'keep_vba=False' and avoid 'read_only' to access merged_cells
        # BUT we don't iterate the cells, so it stays fast.
        wb = load_workbook(
            io.BytesIO(file_content), 
            keep_vba=False, 
            data_only=False
        )
        ws = wb.active
        
        # ws.merged_cells.ranges returns a list of range objects like [A1:C1, D5:D10]
        if ws.merged_cells:
            # We return the string representation (e.g., "A1:B3")
            return [str(m_range) for m_range in ws.merged_cells.ranges]
        return []
    except Exception as e:
        raise Exception(f"Failed to check merged columns: {str(e)}")


def read_json(file_content: bytes) -> pd.DataFrame:
    """Read JSON file"""
    json_data = json.loads(file_content.decode('utf-8'))
    if isinstance(json_data, list):
        return pd.DataFrame(json_data)
    else:
        return pd.DataFrame([json_data])

def read_text(file_content: bytes) -> str:
    """Read text file"""
    return file_content.decode('utf-8')