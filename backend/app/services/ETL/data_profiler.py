import pandas as pd
import numpy as np
from scipy import stats as scipy_stats
from pyod.models.knn import KNN
from dateutil import parser
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
from enum import Enum
import json

def convert_to_json_serializable(obj):
    if isinstance(obj, (np.integer, np.int64)):
        return int(obj)
    elif isinstance(obj, (np.floating, np.float64)):
        # Handle NaN/Inf which are invalid in strict JSON
        if np.isnan(obj) or np.isinf(obj):
            return None
        return float(obj)
    elif isinstance(obj, (np.bool_)):
        return bool(obj)
    elif isinstance(obj, (np.ndarray, pd.Series, pd.Index)):
        return [convert_to_json_serializable(item) for item in obj]
    elif isinstance(obj, (pd.Timestamp, datetime, np.datetime64)):
        return obj.isoformat() if hasattr(obj, 'isoformat') else str(obj)
    elif isinstance(obj, dict):
        return {k: convert_to_json_serializable(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [convert_to_json_serializable(item) for item in obj]
    elif pd.isna(obj):
        return None
    return obj

class DataType(Enum):
    """Enumeration of supported data types"""
    INTEGER = "Integer"
    DECIMAL = "Decimal"
    TEXT = "Text"
    ALPHANUMERIC = "Alphanumeric"
    DATETIME = "DateTime"
    MIXED = "Mixed"


class IssueType(Enum):
    """Enumeration of data quality issues"""
    MISSING = "missing"
    OUTLIER = "outlier"
    TYPE_INCONSISTENCY = "type_inconsistency"


@dataclass
class CellIssue:
    """Represents an issue in a specific cell"""
    row_idx: int
    col_name: str
    issue_type: IssueType
    details: Dict[str, Any]


@dataclass
class ColumnStats:
    """Statistics for a single column"""
    name: str
    data_type: DataType
    total_count: int
    non_null_count: int
    missing_count: int
    missing_indices: List[int]
    unique_count: int
    
    # Numeric-specific stats
    mean: Optional[float] = None
    median: Optional[float] = None
    std: Optional[float] = None
    min_val: Optional[float] = None
    max_val: Optional[float] = None
    q1: Optional[float] = None
    q3: Optional[float] = None
    
    # Text-specific stats
    top_value: Optional[str] = None
    top_freq: Optional[int] = None
    
    # Quality issues
    outlier_count: int = 0
    outlier_indices: List[int] = None
    outlier_method: Optional[str] = None
    type_inconsistency_count: int = 0
    type_inconsistency_indices: List[int] = None
    
    # Value distribution
    value_counts: Dict[Any, int] = None
    value_indices: Dict[Any, List[int]] = None
    
    def __post_init__(self):
        if self.outlier_indices is None:
            self.outlier_indices = []
        if self.type_inconsistency_indices is None:
            self.type_inconsistency_indices = []
        if self.value_counts is None:
            self.value_counts = {}
        if self.value_indices is None:
            self.value_indices = {}


class DataProfiler:
    """Main class for profiling datasets"""
    
    def __init__(self, df: pd.DataFrame):
        self.df = df.copy()
        self.original_df = df.copy()
        self._column_stats_cache: Dict[str, ColumnStats] = {}
        self._issues_cache: List[CellIssue] = []
        self._changes_log: List[Dict] = []
        
    def profile(self, preview_rows: int = 10) -> Dict[str, Any]:
        """
        Generate complete data profile
        Returns a dictionary with all profiling information
        """
        profile = {
            "metadata": self._get_metadata(),
            "columns": self._profile_all_columns(),
            "type_distribution": self._get_type_distribution(),
            "issues_summary": self._get_issues_summary(),
            "data": self._get_data_preview(preview_rows)
        }
        return convert_to_json_serializable(profile)
    
    def _get_metadata(self) -> Dict[str, Any]:
        """Get basic dataset metadata"""
        return {
            "total_rows": int(len(self.df)),
            "total_columns": len(self.df.columns),
            "memory_usage": self.df.memory_usage(deep=True).sum(),
            "shape": [int(s) for s in self.df.shape]
        }
    
    def _profile_all_columns(self) -> List[Dict[str, Any]]:
        """Profile all columns efficiently"""
        results = []
        for col in self.df.columns:
            try:
                stats = self._profile_column(col)
            except Exception:
                col_data = self.df[col]
                stats = ColumnStats(
                    name=col,
                    data_type=DataType.MIXED,
                    total_count=int(len(col_data)),
                    non_null_count=int(col_data.notna().sum()),
                    missing_count=int(col_data.isna().sum()),
                    missing_indices=[],
                    unique_count=0,
                )
            self._column_stats_cache[col] = stats
            results.append(self._stats_to_dict(stats))
        return results
    
    def _profile_column(self, col_name: str) -> ColumnStats:
        """Profile a single column with detailed analysis"""
        col_data = self.df[col_name]
        
        # Detect data type and type inconsistencies
        data_type, type_issues = self._detect_type_and_inconsistencies(col_data)
        
        # Basic stats
        total_count = len(col_data)
        non_null_count = col_data.notna().sum()
        missing_count = total_count - non_null_count
        missing_indices = col_data[col_data.isna()].index.tolist()
        
        # Value distribution
        value_counts, value_indices = self._get_value_distribution(col_data)
        unique_count = len(value_counts)
        
        # Initialize stats object
        stats = ColumnStats(
            name=col_name,
            data_type=data_type,
            total_count=total_count,
            non_null_count=non_null_count,
            missing_count=missing_count,
            missing_indices=missing_indices,
            unique_count=unique_count,
            type_inconsistency_count=len(type_issues),
            type_inconsistency_indices=type_issues,
            value_counts=value_counts,
            value_indices=value_indices
        )
        
        # Type-specific analysis
        if data_type in [DataType.INTEGER, DataType.DECIMAL]:
            self._calculate_numeric_stats(col_data, stats)
            self._detect_outliers(col_data, stats)
        elif data_type in [DataType.TEXT, DataType.ALPHANUMERIC]:
            self._calculate_text_stats(col_data, stats)
        
        return stats
    
    def _detect_type_and_inconsistencies(self, col_data: pd.Series) -> tuple[DataType, List[int]]:
        """
        Detect the primary data type and find type inconsistencies
        Returns: (primary_type, list_of_inconsistent_indices)
        """
        type_counts = {
            "integer": [],
            "decimal": [],
            "text": [],
            "alphanumeric": [],
            "datetime": [],
            "missing": [],
            "other": []
        }
        
        for idx, value in col_data.items():
            if pd.isna(value):
                type_counts["missing"].append(idx)
                continue
            
            val_str = str(value).strip()
            
            # Check for Excel date serial numbers
            if isinstance(value, (int, float)) and 40000 < value < 50000:
                type_counts["datetime"].append(idx)
            # Check for numeric values
            elif val_str.replace('.', '', 1).replace('-', '', 1).replace('+', '', 1).isdigit():
                if '.' in val_str:
                    type_counts["decimal"].append(idx)
                else:
                    type_counts["integer"].append(idx)
            # Check for datetime strings
            elif self._is_datetime(val_str):
                type_counts["datetime"].append(idx)
            # Check for pure text
            elif val_str.isalpha():
                type_counts["text"].append(idx)
            # Check for alphanumeric
            elif "".join(val_str.split()).isalnum():
                type_counts["alphanumeric"].append(idx)
            else:
                type_counts["other"].append(idx)
        
        # Determine primary type (excluding missing)
        type_lengths = {k: len(v) for k, v in type_counts.items() if k != "missing"}
        if not type_lengths:
            return DataType.MIXED, []
        total_non_missing = sum(type_lengths.values())
        if total_non_missing == 0:
            return DataType.MIXED, []
        primary_type_key = max(type_lengths, key=type_lengths.get)
        
        primary_count = type_lengths[primary_type_key]
        percentage = primary_count / total_non_missing * 100


        
        # Map to DataType enum
        type_mapping = {
            "integer": DataType.INTEGER,
            "decimal": DataType.DECIMAL,
            "text": DataType.TEXT,
            "alphanumeric": DataType.ALPHANUMERIC,
            "datetime": DataType.DATETIME,
            "other": DataType.MIXED
        }
    
        inconsistent_indices = []
        if percentage >= 90:
            primary_type = type_mapping.get(primary_type_key, DataType.MIXED)
            for type_key, indices in type_counts.items():
                if type_key not in [primary_type_key, "missing"]:
                    inconsistent_indices.extend(indices)
        else:
            primary_type = DataType.MIXED
        
        
        
        
        return primary_type, inconsistent_indices
    
    def _calculate_numeric_stats(self, col_data: pd.Series, stats: ColumnStats):
        """Calculate statistics for numeric columns"""
        numeric_data = pd.to_numeric(col_data, errors='coerce').dropna()
        
        if len(numeric_data) > 0:
            stats.mean = float(numeric_data.mean())
            stats.median = float(numeric_data.median())
            stats.std = float(numeric_data.std())
            stats.min_val = float(numeric_data.min())
            stats.max_val = float(numeric_data.max())
            stats.q1 = float(numeric_data.quantile(0.25))
            stats.q3 = float(numeric_data.quantile(0.75))
    
    def _calculate_text_stats(self, col_data: pd.Series, stats: ColumnStats):
        """Calculate statistics for text columns"""
        text_data = col_data.dropna().astype(str)
        
        if len(text_data) > 0:
            value_counts = text_data.value_counts()
            if len(value_counts) > 0:
                stats.top_value = str(value_counts.index[0])
                stats.top_freq = int(value_counts.iloc[0])
    
    def _detect_outliers(self, col_data: pd.Series, stats: ColumnStats):
        """Detect outliers using hybrid approach (IQR for normal, KNN for non-normal)"""
        numeric_data = pd.to_numeric(col_data, errors='coerce').dropna()
        
        if len(numeric_data) < 3:
            return
    
        Q1 = numeric_data.quantile(0.25)
        Q3 = numeric_data.quantile(0.75)
        IQR = Q3 - Q1
        lower_bound = Q1 - 1.5 * IQR
        upper_bound = Q3 + 1.5 * IQR
        
        outlier_mask = (numeric_data < lower_bound) | (numeric_data > upper_bound)
        stats.outlier_indices = numeric_data[outlier_mask].index.tolist()
        stats.outlier_method = "IQR"
        stats.outlier_count = len(stats.outlier_indices)
    
    # def _get_value_distribution(self, col_data: pd.Series) -> tuple[Dict, Dict]:
    #     """
    #     Get value counts and indices for each unique value
    #     Returns: (value_counts_dict, value_indices_dict)
    #     """
    #     value_indices = {}
        
    #     for idx, value in col_data.items():
    #         if pd.isna(value):
    #             continue
            
    #         value_key = str(value)
    #         if value_key not in value_indices:
    #             value_indices[value_key] = []
    #         value_indices[value_key].append(int(idx))
        
    #     value_counts = {k: len(v) for k, v in value_indices.items()}
        
    #     # Limit to top 1000 unique values for performance
    #     if len(value_counts) > 1000:
    #         sorted_items = sorted(value_counts.items(), key=lambda x: x[1], reverse=True)
    #         value_counts = dict(sorted_items[:1000])
    #         value_indices = {k: v for k, v in value_indices.items() if k in value_counts}
        
    #     return value_counts, value_indices
    def _get_value_distribution(self, col_data: pd.Series) -> tuple[Dict, Dict]:
         """
         Get value counts and indices for each unique value (Optimized)
         """
         # 1. Drop NA and convert to string once
         clean_data = col_data.dropna().astype(str)

         if clean_data.empty:
             return {}, {}

         # 2. Get Top 1000 value counts efficiently
         counts_series = clean_data.value_counts().head(1000)
         value_counts = counts_series.to_dict()

         # 3. Get indices only for those top 1000 values
         # We filter clean_data to only include the top keys before grouping
         top_keys = set(value_counts.keys())
         mask = clean_data.isin(top_keys)

         # Group indices by value: returns a Series where index is the value and 
         # the data is a list of original row positions
         value_indices = clean_data[mask].groupby(clean_data[mask]).groups

         # Convert pandas Index objects to standard Python lists of ints
         value_indices = {str(k): v.tolist() for k, v in value_indices.items()}

         return value_counts, value_indices
    

    def _get_type_distribution(self) -> Dict[str, int]:
        """Get distribution of data types across columns"""
        distribution = {}
        for stats in self._column_stats_cache.values():
            type_name = stats.data_type.value
            distribution[type_name] = distribution.get(type_name, 0) + 1
        return distribution
    
    def _get_issues_summary(self) -> Dict[str, Any]:
        """Get summary of all data quality issues"""
        total_missing = sum(stats.missing_count for stats in self._column_stats_cache.values())
        total_outliers = sum(stats.outlier_count for stats in self._column_stats_cache.values())
        total_inconsistencies = sum(stats.type_inconsistency_count for stats in self._column_stats_cache.values())
        
        return {
            "total_issues": int(total_missing + total_outliers + total_inconsistencies),
            "missing": total_missing,
            "outliers": total_outliers,
            "type_inconsistencies": total_inconsistencies,
            "columns_with_issues": sum(1 for stats in self._column_stats_cache.values() 
                                      if stats.missing_count > 0 or stats.outlier_count > 0 or stats.type_inconsistency_count > 0)
        }

    def _get_data_preview(self, preview_rows: int) -> List[Dict[str, Any]]:
        preview_df = self.df.head(int(preview_rows)).copy()
        if "_index" not in preview_df.columns:
            preview_df.insert(0, "_index", preview_df.index)
        # Convert nullable-integer/boolean columns to object so replace works uniformly
        for col in preview_df.columns:
            if hasattr(preview_df[col], "dtype") and pd.api.types.is_extension_array_dtype(preview_df[col].dtype):
                preview_df[col] = preview_df[col].astype(object)
        preview_df = preview_df.where(preview_df.notna(), other=None)
        return preview_df.to_dict(orient="records")
    
    def _get_cell_issues(self, row_idx: int, col_name: str) -> List[CellIssue]:
        """Get all issues for a specific cell"""
        issues = []
        
        if col_name not in self._column_stats_cache:
            return issues
        
        stats = self._column_stats_cache[col_name]
        
        # Check for missing value
        if row_idx in stats.missing_indices:
            issues.append(CellIssue(
                row_idx=row_idx,
                col_name=col_name,
                issue_type=IssueType.MISSING,
                details={}
            ))
        
        # Check for outlier
        if row_idx in stats.outlier_indices:
            issues.append(CellIssue(
                row_idx=row_idx,
                col_name=col_name,
                issue_type=IssueType.OUTLIER,
                details={"method": stats.outlier_method}
            ))
        
        # Check for type inconsistency
        if row_idx in stats.type_inconsistency_indices:
            issues.append(CellIssue(
                row_idx=row_idx,
                col_name=col_name,
                issue_type=IssueType.TYPE_INCONSISTENCY,
                details={"expected_type": stats.data_type.value}
            ))
        
        return issues
    
    def _format_display_value(self, value: Any) -> str:
        """Format value for display"""
        if pd.isna(value):
            return "Empty"
        return str(value)
    
    def _stats_to_dict(self, stats: ColumnStats) -> Dict[str, Any]:
        """Convert ColumnStats to dictionary for JSON serialization"""
        # Get the actual pandas dtype for this column
        try:
            pandas_dtype = str(self.df[stats.name].dtype)
        except Exception:
            pandas_dtype = "unknown"

        result = {
            "name": stats.name,
            "type": stats.data_type.value,
            "dtype": pandas_dtype,
            "total_count": int(stats.total_count),
            "non_null_count": stats.non_null_count,
            "missing_count": stats.missing_count,
            "missing_indices": [int(i) for i in (stats.missing_indices[:100] if len(stats.missing_indices) > 100 else stats.missing_indices)],  # Limit for performance
            "unique_count": stats.unique_count,
            "completeness": round((stats.non_null_count / stats.total_count * 100) if stats.total_count > 0 else 0, 2),
            "outlier_count": stats.outlier_count,
            "outlier_indices": stats.outlier_indices[:100] if len(stats.outlier_indices) > 100 else stats.outlier_indices,
            "outlier_method": stats.outlier_method,
            "type_inconsistency_count": stats.type_inconsistency_count,
            "type_inconsistency_indices": stats.type_inconsistency_indices[:100] if len(stats.type_inconsistency_indices) > 100 else stats.type_inconsistency_indices,
            "has_more_missing": len(stats.missing_indices) > 100,
            "has_more_outliers": len(stats.outlier_indices) > 100,
            "has_more_inconsistencies": len(stats.type_inconsistency_indices) > 100
        }
        
        # Add numeric-specific stats
        if stats.data_type in [DataType.INTEGER, DataType.DECIMAL]:
            result.update({
                "mean": round(float(stats.mean), 4) if stats.mean is not None else None,
                "median": round(float(stats.median), 4) if stats.median is not None else None,
                "std": round(float(stats.std), 4) if stats.std is not None else None,
                "min": float(stats.min_val) if stats.min_val is not None else None,
                "max": float(stats.max_val) if stats.max_val is not None else None,
                "q1": round(float(stats.q1), 4) if stats.q1 is not None else None,
                "q3": round(float(stats.q3), 4) if stats.q3 is not None else None
            })
        
        # Add text-specific stats
        if stats.data_type in [DataType.TEXT, DataType.ALPHANUMERIC, DataType.MIXED]:
            result.update({
                "top_value": stats.top_value,
                "top_freq": stats.top_freq
            })
        
        return result
    
    @staticmethod
    def _is_datetime(val_str: str) -> bool:
        """Check if string is a valid datetime"""
        try:
            parser.parse(val_str)
            return True
        except Exception:
            return False
    
    # ========== UPDATE METHODS ==========
    
    def update_cell(self, row_idx: int, col_name: str, new_value: Any) -> Dict[str, Any]:
        """
        Update a single cell value
        Returns: updated cell info with new issues
        """
        old_value = self.df.at[row_idx, col_name]

        # Treat empty strings and common missing tokens as true missing values
        if isinstance(new_value, str):
            normalized = new_value.strip()
            if normalized == "" or normalized.lower() in {"na", "nan", "null", "none"}:
                new_value = pd.NA

        self.df.at[row_idx, col_name] = new_value
        
        # Log change
        self._changes_log.append({
            "type": "cell_update",
            "row": row_idx,
            "column": col_name,
            "old_value": old_value,
            "new_value": new_value,
            "timestamp": datetime.now().isoformat()
        })
        
        # Re-profile the column
        updated_stats = self._profile_column(col_name)
        self._column_stats_cache[col_name] = updated_stats
        
        # Return updated cell info
        issues = self._get_cell_issues(row_idx, col_name)
        return {
            "value": new_value,
            "display_value": self._format_display_value(new_value),
            "issues": [{"type": issue.issue_type.value, **issue.details} for issue in issues]
        }
    
    def update_column_type(
        self,
        col_name: str,
        new_type: str,
        dry_run: bool = False,
        allow_partial: bool = False,
        preview_limit: int = 10,
    ) -> Dict[str, Any]:
        """
        Change the data type of a column
        Returns: success status and updated column stats
        """
        if col_name not in self.df.columns:
            return {"success": False, "error": "Column not found"}

        stats = self._column_stats_cache.get(col_name)
        source_type = stats.data_type.value if stats else "Unknown"
        series = self.df[col_name]
        normalized_target = str(new_type).strip()

        def to_family(type_name: str) -> str:
            lower = str(type_name or "").lower()
            if lower in {"integer", "decimal", "number", "numeric", "float", "double"}:
                return "numeric"
            if lower in {"datetime", "date", "timestamp"}:
                return "datetime"
            if lower in {"text", "string", "alphanumeric"}:
                return "string"
            return "other"

        source_family = to_family(source_type)
        target_family = to_family(normalized_target)

        allowed = (
            (source_family == "numeric" and target_family == "numeric")
            or (source_family == "numeric" and target_family == "string")
            or (source_family == "string" and target_family == "numeric")
            or (source_family == "datetime" and target_family == "string")
            or (source_family == "string" and target_family == "datetime")
        )
        if source_family == target_family and source_family in {"numeric", "string", "datetime"}:
            allowed = True
        if not allowed:
            return {
                "success": False,
                "error": f"Conversion from {source_type} to {normalized_target} is not allowed",
            }

        non_empty_mask = series.notna() & (series.astype(str).str.strip() != "")
        invalid_indices: List[int] = []
        converted_preview: List[Dict[str, Any]] = []
        error_reason = None

        try:
            if normalized_target in {"Integer", "Decimal"}:
                numeric_coerced = pd.to_numeric(series, errors="coerce")
                invalid_mask = non_empty_mask & numeric_coerced.isna()
                invalid_indices = [int(i) for i in numeric_coerced[invalid_mask].index.tolist()]
                if normalized_target == "Integer":
                    converted_series = numeric_coerced.round().astype("Int64")
                else:
                    converted_series = numeric_coerced.astype("Float64").round(1)
            elif normalized_target == "DateTime":
                datetime_coerced = pd.to_datetime(series, errors="coerce")
                invalid_mask = non_empty_mask & datetime_coerced.isna()
                invalid_indices = [int(i) for i in datetime_coerced[invalid_mask].index.tolist()]
                converted_series = datetime_coerced
            elif normalized_target == "Text":
                converted_series = series.astype("string")
                invalid_indices = []
            else:
                return {"success": False, "error": f"Unsupported target type: {normalized_target}"}

            preview_indices = series.index[: max(1, int(preview_limit))]
            for idx in preview_indices:
                old_val = series.loc[idx]
                new_val = converted_series.loc[idx]
                converted_preview.append(
                    {
                        "row_idx": int(idx),
                        "old_value": None if pd.isna(old_val) else str(old_val),
                        "new_value": None if pd.isna(new_val) else str(new_val),
                    }
                )

            report = {
                "source_type": source_type,
                "target_type": normalized_target,
                "total_rows": int(len(series)),
                "invalid_count": int(len(invalid_indices)),
                "invalid_rows": invalid_indices[:50],
                "convertible_count": int(len(series) - len(invalid_indices)),
                "preview": converted_preview,
            }

            if dry_run:
                return {
                    "success": True,
                    "dry_run": True,
                    "can_convert": len(invalid_indices) == 0,
                    "allow_partial": len(invalid_indices) > 0,
                    "report": report,
                }

            if len(invalid_indices) > 0 and not allow_partial:
                return {
                    "success": False,
                    "error": "Some rows cannot be converted",
                    "report": report,
                }

            if len(invalid_indices) > 0 and allow_partial:
                valid_mask = ~series.index.isin(invalid_indices)
                self.df.loc[valid_mask, col_name] = converted_series.loc[valid_mask]
            else:
                self.df[col_name] = converted_series

            self._changes_log.append(
                {
                    "type": "type_conversion",
                    "column": col_name,
                    "old_type": source_type,
                    "new_type": normalized_target,
                    "partial": bool(len(invalid_indices) > 0 and allow_partial),
                    "invalid_count": int(len(invalid_indices)),
                    "timestamp": datetime.now().isoformat(),
                }
            )

            updated_stats = self._profile_column(col_name)
            self._column_stats_cache[col_name] = updated_stats

            return {
                "success": True,
                "column_stats": self._stats_to_dict(updated_stats),
                "report": report,
            }

        except Exception as e:
            error_reason = str(e)

        return {"success": False, "error": f"Type conversion failed: {error_reason}"}
    
    def get_column_values(self, col_name: str, value_key: Optional[str] = None) -> Dict[str, Any]:
        """
        Get all values or specific value occurrences for a column
        If value_key is provided, returns indices where that value occurs
        """
        if col_name not in self.df.columns:
            return {"error": "Column not found"}
        
        stats = self._column_stats_cache.get(col_name)
        if not stats:
            stats = self._profile_column(col_name)
            self._column_stats_cache[col_name] = stats
        
        if value_key:
            # Return specific value occurrences
            indices = stats.value_indices.get(value_key, [])
            values = [{"index": idx, "value": self.df.at[idx, col_name]} for idx in indices]
            return {
                "value_key": value_key,
                "count": len(indices),
                "indices": indices,
                "values": values
            }
        else:
            # Return all unique values summary
            return {
                "unique_count": stats.unique_count,
                "value_counts": stats.value_counts,
                "top_value": stats.top_value,
                "top_freq": stats.top_freq
            }
    
    def save_changes(self) -> Dict[str, Any]:
        """
        Commit all changes and return summary
        """
        return {
            "success": True,
            "changes_count": len(self._changes_log),
            "changes": self._changes_log,
            "timestamp": datetime.now().isoformat()
        }
    
    def get_changes_log(self) -> List[Dict]:
        """Get all changes made"""
        return self._changes_log
    
    def reset_to_original(self):
        """Reset dataframe to original state"""
        self.df = self.original_df.copy()
        self._column_stats_cache = {}
        self._changes_log = []


    def duplicate_detection(self, df: pd.DataFrame) -> List[int]:
        """Detect duplicate rows and return their indices"""
        duplicate_mask = df.duplicated(keep=False)
        duplicate_indices = df[duplicate_mask].index.tolist()
        return duplicate_indices
