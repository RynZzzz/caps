// // frontend/src/hooks/useDataProfiler.js

// import { useState, useCallback, useEffect } from "react";
// import ApiService from "../../services/api";

// export const useDataProfiler = () => {
//   // Initialize from localStorage if available
//   const [sessionId, setSessionId] = useState(() => {
//     try {
//       return localStorage.getItem("cleanlogic_session_id");
//     } catch {
//       return null;
//     }
//   });

//   const [filename, setFilename] = useState(() => {
//     try {
//       return localStorage.getItem("cleanlogic_filename");
//     } catch {
//       return null;
//     }
//   });

//   const [profile, setProfile] = useState(null);
//   const [selectedColumn, setSelectedColumn] = useState(null);
//   const [selectedColumnDetails, setSelectedColumnDetails] = useState(null);
//   const [highlightMode, setHighlightMode] = useState("all");
//   const [isLoading, setIsLoading] = useState(false);
//   const [error, setError] = useState(null);
//   const [pendingChanges, setPendingChanges] = useState(new Map());
//   const [changeCount, setChangeCount] = useState(0);

//   // Restore session on mount
//   useEffect(() => {
//     const restoreSession = async () => {
//       if (sessionId && !profile) {
//         setIsLoading(true);
//         try {
//           const restoredProfile = await ApiService.getProfile(sessionId);
//           setProfile(restoredProfile);
//         } catch (err) {
//           console.error("Failed to restore session:", err);
//           // Clear invalid session
//           localStorage.removeItem("cleanlogic_session_id");
//           localStorage.removeItem("cleanlogic_filename");
//           setSessionId(null);
//           setFilename(null);
//         } finally {
//           setIsLoading(false);
//         }
//       }
//     };

//     restoreSession();
//   }, []); // Only run once on mount

//   // Persist session ID and filename to localStorage
//   useEffect(() => {
//     if (sessionId) {
//       localStorage.setItem("cleanlogic_session_id", sessionId);
//     } else {
//       localStorage.removeItem("cleanlogic_session_id");
//     }
//   }, [sessionId]);

//   useEffect(() => {
//     if (filename) {
//       localStorage.setItem("cleanlogic_filename", filename);
//     } else {
//       localStorage.removeItem("cleanlogic_filename");
//     }
//   }, [filename]);

//   // Upload file
//   const uploadFile = useCallback(async (file) => {
//     setIsLoading(true);
//     setError(null);

//     try {
//       const result = await ApiService.uploadFile(file);
//       setSessionId(result.session_id);
//       setFilename(result.filename);
//       setProfile(result.profile);
//       setPendingChanges(new Map());
//       setChangeCount(0);
//     } catch (err) {
//       setError(err.response?.data?.detail || "Failed to upload file");
//       throw err;
//     } finally {
//       setIsLoading(false);
//     }
//   }, []);

//   // Refresh profile
//   const refreshProfile = useCallback(async () => {
//     if (!sessionId) return;

//     setIsLoading(true);
//     try {
//       const updatedProfile = await ApiService.getProfile(sessionId);
//       setProfile(updatedProfile);

//       // Refresh selected column if exists
//       if (selectedColumn) {
//         const columnDetails = await ApiService.getColumnDetails(
//           sessionId,
//           selectedColumn,
//         );
//         setSelectedColumnDetails(columnDetails.column_stats);
//       }
//     } catch (err) {
//       setError(err.response?.data?.detail || "Failed to refresh profile");
//     } finally {
//       setIsLoading(false);
//     }
//   }, [sessionId, selectedColumn]);

//   // Select column
//   const selectColumn = useCallback(
//     async (columnName) => {
//       setSelectedColumn(columnName);

//       if (!columnName || !sessionId) {
//         setSelectedColumnDetails(null);
//         return;
//       }

//       setIsLoading(true);
//       try {
//         const columnDetails = await ApiService.getColumnDetails(
//           sessionId,
//           columnName,
//         );
//         setSelectedColumnDetails(columnDetails);
//       } catch (err) {
//         setError(err.response?.data?.detail || "Failed to get column details");
//       } finally {
//         setIsLoading(false);
//       }
//     },
//     [sessionId],
//   );

//   // Update cell
//   // frontend/src/hooks/useDataProfiler.js

//   const updateCell = useCallback(
//     async (rowIdx, colName, newValue) => {
//       if (!sessionId) return;

//       try {
//         // 1. Send the update to the Backend
//         const result = await ApiService.updateCell(
//           sessionId,
//           rowIdx,
//           colName,
//           newValue,
//         );

//         if (result.success) {
//           // 2. Update the Local Profile State (Immediate UI Feedback)
//           // We create a NEW object reference to trigger React re-renders
//           setProfile((prevProfile) => {
//             if (!prevProfile) return prevProfile;
//             z;

//             return {
//               ...prevProfile,
//               // Update the columns array for the Grid/Overview
//               columns: prevProfile.columns.map((col) =>
//                 col.name === colName ? result.column_stats : col,
//               ),
//               // Update the data preview array specifically for the tbody
//               data: {
//                 ...prevProfile.data,
//                 data: prevProfile.data.data.map((row, idx) => {
//                   if (idx === rowIdx) {
//                     // Reconstruct the cell object {value, display_value, issues}
//                     // to match the backend's expected structure for the table
//                     return {
//                       ...row,
//                       [colName]: result.cell_info,
//                     };
//                   }
//                   return row;
//                 }),
//               },
//             };
//           });

//           // 3. Update the Side Panel (Details)
//           if (selectedColumn === colName) {
//             setSelectedColumnDetails(result.column_stats);
//           }

//           // 4. Update the "Issues Found" Cards (Global Sync)
//           // This re-fetches the issues_summary and metadata from the server
//           // to ensure the top cards reflect the new totals.
//           await refreshProfile();

//           // 5. Update Change Tracking
//           setChangeCount((prev) => prev + 1);
//           const changeKey = `${rowIdx}-${colName}`;
//           setPendingChanges((prev) => {
//             const updated = new Map(prev);
//             updated.set(changeKey, { rowIdx, colName, newValue });
//             return updated;
//           });
//         }
//       } catch (err) {
//         setError(err.response?.data?.detail || "Failed to update cell");
//         throw err;
//       }
//     },
//     [sessionId, selectedColumn, refreshProfile], // Dependencies
//   );

//   const handleValueUpdated = async () => {
//     // Instead of a full reload, just fetch the updated profile JSON
//     const updatedProfile = await ApiService.getProfile(sessionId);
//     setProfile(updatedProfile.profile); // This triggers all useMemo cards to recalculate
//   };
//   // Batch update cells
//   const batchUpdateCells = useCallback(
//     async (updates) => {
//       if (!sessionId) return;

//       setIsLoading(true);
//       try {
//         const result = await ApiService.batchUpdateCells(sessionId, updates);

//         // Track pending changes
//         updates.forEach((update) => {
//           const changeKey = `${update.row_idx}-${update.col_name}`;
//           setPendingChanges((prev) => {
//             const updated = new Map(prev);
//             updated.set(changeKey, update);
//             return updated;
//           });
//         });
//         setChangeCount((prev) => prev + updates.length);

//         // Update profile
//         if (profile) {
//           setProfile((prevProfile) => {
//             if (!prevProfile) return prevProfile;

//             return {
//               ...prevProfile,
//               columns: prevProfile.columns.map(
//                 (col) => result.updated_columns[col.name] || col,
//               ),
//             };
//           });
//         }

//         // Update selected column if affected
//         if (selectedColumn && result.updated_columns[selectedColumn]) {
//           setSelectedColumnDetails(result.updated_columns[selectedColumn]);
//         }

//         await refreshProfile();
//       } catch (err) {
//         setError(err.response?.data?.detail || "Failed to batch update cells");
//         throw err;
//       } finally {
//         setIsLoading(false);
//       }
//     },
//     [sessionId, profile, selectedColumn, refreshProfile],
//   );

//   // Update column type
//   const updateColumnType = useCallback(
//     async (colName, newType) => {
//       if (!sessionId) return;

//       setIsLoading(true);
//       try {
//         const result = await ApiService.updateColumnType(
//           sessionId,
//           colName,
//           newType,
//         );

//         if (!result.success) {
//           throw new Error(result.error || "Failed to update column type");
//         }

//         setChangeCount((prev) => prev + 1);

//         // Refresh profile to get updated stats
//         await refreshProfile();
//       } catch (err) {
//         setError(
//           err.response?.data?.detail ||
//             err.message ||
//             "Failed to update column type",
//         );
//         throw err;
//       } finally {
//         setIsLoading(false);
//       }
//     },
//     [sessionId, refreshProfile],
//   );

//   // Get column values
//   const getColumnValues = useCallback(
//     async (columnName, params = {}) => {
//       if (!sessionId) return null;

//       try {
//         return await ApiService.getColumnValues(sessionId, columnName, params);
//       } catch (err) {
//         setError(err.response?.data?.detail || "Failed to get column values");
//         throw err;
//       }
//     },
//     [sessionId],
//   );

//   // Save changes
//   const saveChanges = useCallback(async () => {
//     if (!sessionId) return;

//     setIsLoading(true);
//     try {
//       await ApiService.saveChanges(sessionId);
//       setPendingChanges(new Map());
//       setChangeCount(0);
//       await refreshProfile();
//     } catch (err) {
//       setError(err.response?.data?.detail || "Failed to save changes");
//       throw err;
//     } finally {
//       setIsLoading(false);
//     }
//   }, [sessionId, refreshProfile]);

//   // Reset changes
//   const resetChanges = useCallback(async () => {
//     if (!sessionId) return;

//     setIsLoading(true);
//     try {
//       const result = await ApiService.resetChanges(sessionId);
//       setProfile(result.profile);
//       setPendingChanges(new Map());
//       setChangeCount(0);

//       if (selectedColumn) {
//         const columnDetails = await ApiService.getColumnDetails(
//           sessionId,
//           selectedColumn,
//         );
//         setSelectedColumnDetails(columnDetails);
//       }
//     } catch (err) {
//       setError(err.response?.data?.detail || "Failed to reset changes");
//       throw err;
//     } finally {
//       setIsLoading(false);
//     }
//   }, [sessionId, selectedColumn]);

//   // Get changes log
//   const getChangesLog = useCallback(async () => {
//     if (!sessionId) return [];

//     try {
//       const result = await ApiService.getChangesLog(sessionId);
//       return result.changes;
//     } catch (err) {
//       setError(err.response?.data?.detail || "Failed to get changes log");
//       return [];
//     }
//   }, [sessionId]);

//   return {
//     // State
//     sessionId,
//     filename,
//     profile,
//     selectedColumn,
//     selectedColumnDetails,
//     highlightMode,
//     isLoading,
//     error,
//     pendingChanges,
//     changeCount,

//     // Actions
//     uploadFile,
//     selectColumn,
//     setHighlightMode,
//     updateCell,
//     batchUpdateCells,
//     updateColumnType,
//     getColumnValues,
//     saveChanges,
//     resetChanges,
//     getChangesLog,
//     refreshProfile,
//   };
// };

/**
 * useDataProfiler.js  — extended hook
 *
 * Adds to the original profile/cell-edit capabilities:
 *   • imputeColumn / batchImpute
 *   • handleDuplicates
 *   • handleOutliers / batchOutliers
 *   • visualize / getVisualizableColumns
 *   • getCleaningSteps
 *   • exportCsv / exportExcel
 */

import { useState, useCallback, useEffect } from "react";
import ApiService from "../../services/api"; // adjust path as needed
import { invalidateProject, prefetch } from "../../cache/sessionCache";

export const useDataProfiler = () => {
  // ── Persisted state ───────────────────────────────────────────────────────
  const [sessionId, setSessionId] = useState(() => {
    try {
      return localStorage.getItem("cleanlogic_session_id");
    } catch {
      return null;
    }
  });

  const [filename, setFilename] = useState(() => {
    try {
      return localStorage.getItem("cleanlogic_filename");
    } catch {
      return null;
    }
  });

  // ── UI state ──────────────────────────────────────────────────────────────
  const [profile, setProfile] = useState(null);
  const [selectedColumn, setSelectedColumn] = useState(null);
  const [selectedColumnDetails, setSelectedColumnDetails] = useState(null);
  const [highlightMode, setHighlightMode] = useState("none");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState(null);
  const [pendingChanges, setPendingChanges] = useState(new Map());
  const [changeCount, setChangeCount] = useState(0);

  // ── New: cleaning & viz state ─────────────────────────────────────────────
  const [cleaningSteps, setCleaningSteps] = useState([]);
  const [vizColumns, setVizColumns] = useState([]);
  const [lastChartData, setLastChartData] = useState(null);
  const [cleaningResult, setCleaningResult] = useState(null); // last op result

  // ── Restore session on mount ──────────────────────────────────────────────
  useEffect(() => {
    if (!sessionId || profile) return;
    setIsLoading(true);
    ApiService.getProfile(sessionId)
      .then((p) => { setProfile(p); prefetch(sessionId); })
      .catch((err) => {
        // Only clear the session if the server explicitly says it doesn't exist
        // (404). Transient errors (network, 500) should NOT wipe localStorage —
        // the session may still be valid when connectivity is restored.
        const status = err?.response?.status;
        if (status === 404 || status === 401) {
          localStorage.removeItem("cleanlogic_session_id");
          localStorage.removeItem("cleanlogic_filename");
          setSessionId(null);
          setFilename(null);
        }
        // For other errors, leave sessionId intact so navigation still works
      })
      .finally(() => setIsLoading(false));
  }, []); // eslint-disable-line

  // ── Persist session to localStorage ──────────────────────────────────────
  useEffect(() => {
    sessionId
      ? localStorage.setItem("cleanlogic_session_id", sessionId)
      : localStorage.removeItem("cleanlogic_session_id");
  }, [sessionId]);

  useEffect(() => {
    filename
      ? localStorage.setItem("cleanlogic_filename", filename)
      : localStorage.removeItem("cleanlogic_filename");
  }, [filename]);

  // ── Helpers ───────────────────────────────────────────────────────────────

  const _setErr = (err) =>
    setError(typeof err === "string" ? err : err?.message || "Unknown error");

  /** After a cleaning op, update profile + steps from the response. */
  const _applyCleanResult = useCallback((result) => {
    if (result.profile) setProfile(result.profile);
    setCleaningResult(result);
    setChangeCount((n) => n + 1);
  }, []);

  // ── Upload ────────────────────────────────────────────────────────────────

  const uploadFile = useCallback(async (file) => {
    setIsLoading(true);
    setError(null);
    try {
      const result = await ApiService.uploadFile(file);
      setSessionId(result.session_id);
      setFilename(result.filename);
      // Fetch a slightly larger preview so users can see more changes
      const p = await ApiService.getProfile(result.session_id, 50);
      setProfile(p);
      setPendingChanges(new Map());
      setChangeCount(0);
      setCleaningSteps([]);
      // Return merge info so the upload page can prompt the user
      return {
        session_id: result.session_id,
        has_merges: result.has_merges || false,
        merged_cells: result.merged_cells || [],
      };
    } catch (err) {
      _setErr(err);
      throw err;
    } finally {
      setIsLoading(false);
    }
  }, []);

  const loadSession = useCallback(async (session_id, file_name) => {
    if (!session_id) return;
    setIsLoading(true);
    setError(null);
    try {
      setSessionId(session_id);
      setFilename(file_name || "");
      const p = await ApiService.getProfile(session_id, 50);
      setProfile(p);
      setPendingChanges(new Map());
      setChangeCount(0);
      setCleaningSteps([]);
    } catch (err) {
      _setErr(err);
      throw err;
    } finally {
      setIsLoading(false);
    }
  }, []);

  // ── Refresh ───────────────────────────────────────────────────────────────

  const refreshProfile = useCallback(async () => {
    if (!sessionId) return;
    setIsLoading(true);
    try {
      const p = await ApiService.getProfile(sessionId, 200);
      setProfile(p);
      if (selectedColumn) {
        const d = await ApiService.getColumnDetails(sessionId, selectedColumn);
        setSelectedColumnDetails(d);
      }
    } catch (err) {
      _setErr(err);
    } finally {
      setIsLoading(false);
    }
  }, [sessionId, selectedColumn]);

  // ── Column selection ──────────────────────────────────────────────────────

  const selectColumn = useCallback(
    async (columnName) => {
      setSelectedColumn(columnName);
      if (!columnName || !sessionId) {
        setSelectedColumnDetails(null);
        return;
      }
      setIsLoading(true);
      try {
        const d = await ApiService.getColumnDetails(sessionId, columnName);
        setSelectedColumnDetails(d);
      } catch (err) {
        _setErr(err);
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId],
  );

  // ── Cell edits ────────────────────────────────────────────────────────────

  const updateCell = useCallback(
    async (rowIdx, colName, newValue) => {
      if (!sessionId) return;
      try {
        const result = await ApiService.updateCell(
          sessionId,
          rowIdx,
          colName,
          newValue,
        );
        if (result.success) {
          setProfile((prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              columns: prev.columns.map((c) =>
                c.name === colName ? result.column_stats : c,
              ),
              data: {
                ...prev.data,
                data: prev.data.data.map((row, idx) =>
                  idx === rowIdx
                    ? { ...row, [colName]: result.cell_info }
                    : row,
                ),
              },
            };
          });
          if (selectedColumn === colName)
            setSelectedColumnDetails(result.column_stats);
          await refreshProfile();
          await ApiService.saveChanges(sessionId);
          setPendingChanges(new Map());
          setChangeCount(0);
        }
      } catch (err) {
        _setErr(err);
        throw err;
      }
    },
    [sessionId, selectedColumn, refreshProfile],
  );

  const batchUpdateCells = useCallback(
    async (updates) => {
      if (!sessionId) return;
      setIsLoading(true);
      try {
        const result = await ApiService.batchUpdateCells(sessionId, updates);
        if (profile) {
          setProfile((prev) =>
            prev
              ? {
                  ...prev,
                  columns: prev.columns.map(
                    (c) => result.updated_columns[c.name] || c,
                  ),
                }
              : prev,
          );
        }
        if (selectedColumn && result.updated_columns[selectedColumn])
          setSelectedColumnDetails(result.updated_columns[selectedColumn]);
        await refreshProfile();
        await ApiService.saveChanges(sessionId);
        setPendingChanges(new Map());
        setChangeCount(0);
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, profile, selectedColumn, refreshProfile],
  );

  const updateColumnType = useCallback(
    async (colName, newType) => {
      if (!sessionId) return;
      setIsLoading(true);
      try {
        const result = await ApiService.updateColumnType(
          sessionId,
          colName,
          newType,
        );
        if (!result.success)
          throw new Error(result.error || "Failed to update column type");
        setChangeCount((n) => n + 1);
        await refreshProfile();
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, refreshProfile],
  );

  const getColumnValues = useCallback(
    async (columnName, params = {}) => {
      if (!sessionId) return null;
      try {
        return await ApiService.getColumnValues(sessionId, columnName, params);
      } catch (err) {
        _setErr(err);
        throw err;
      }
    },
    [sessionId],
  );

  const saveChanges = useCallback(async () => {
    if (!sessionId) return;
    setIsLoading(true);
    try {
      await ApiService.saveChanges(sessionId);
      setPendingChanges(new Map());
      setChangeCount(0);
      await refreshProfile();
    } catch (err) {
      _setErr(err);
      throw err;
    } finally {
      setIsLoading(false);
    }
  }, [sessionId, refreshProfile]);

  const resetChanges = useCallback(async () => {
    if (!sessionId) return;
    setIsLoading(true);
    try {
      const result = await ApiService.resetChanges(sessionId);
      setProfile(result.profile);
      setPendingChanges(new Map());
      setChangeCount(0);
      setCleaningSteps([]);
      if (selectedColumn) {
        const d = await ApiService.getColumnDetails(sessionId, selectedColumn);
        setSelectedColumnDetails(d);
      }
    } catch (err) {
      _setErr(err);
      throw err;
    } finally {
      setIsLoading(false);
    }
  }, [sessionId, selectedColumn]);

  const getChangesLog = useCallback(async () => {
    if (!sessionId) return [];
    try {
      const r = await ApiService.getChangesLog(sessionId);
      return r.changes;
    } catch (err) {
      _setErr(err);
      return [];
    }
  }, [sessionId]);

  // ── ─── CLEANING OPERATIONS ────────────────────────────────────────────────

  /**
   * Impute missing values in a single column.
   * @param {{ column: string, strategy: "mean"|"median"|"mode"|"knn"|"constant"|"remove_rows", constant_value?: any, knn_neighbors?: number }} params
   */
  const imputeColumn = useCallback(
    async (params) => {
      if (!sessionId) return;
      setIsLoading(true);
      setError(null);
      try {
        const result = await ApiService.imputeColumn(sessionId, params);
        _applyCleanResult(result);
        await refreshProfile();
        const steps = await ApiService.getCleaningSteps(sessionId);
        setCleaningSteps(steps.steps || []);
        invalidateProject(sessionId);
        return result;
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, _applyCleanResult, refreshProfile],
  );

  /**
   * Batch impute multiple columns.
   * @param {Array<ImputeParams>} operations
   */
  const batchImpute = useCallback(
    async (operations) => {
      if (!sessionId) return;
      setIsLoading(true);
      setError(null);
      try {
        const result = await ApiService.batchImpute(sessionId, operations);
        _applyCleanResult(result);
        await refreshProfile();
        const steps = await ApiService.getCleaningSteps(sessionId);
        setCleaningSteps(steps.steps || []);
        invalidateProject(sessionId);
        return result;
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, _applyCleanResult, refreshProfile],
  );

  /**
   * Handle duplicate rows.
   * @param {{ columns?: string[], strategy: "remove_all"|"keep_first"|"keep_last"|"keep_all" }} params
   */
  const handleDuplicates = useCallback(
    async (params) => {
      if (!sessionId) return;
      setIsLoading(true);
      setError(null);
      try {
        const result = await ApiService.handleDuplicates(sessionId, params);
        _applyCleanResult(result);
        await refreshProfile();
        const steps = await ApiService.getCleaningSteps(sessionId);
        setCleaningSteps(steps.steps || []);
        invalidateProject(sessionId);
        return result;
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, _applyCleanResult, refreshProfile],
  );

  /**
   * Handle outliers in a column.
   * @param {{ column: string, strategy: "iqr_cap"|"iqr_remove"|"zscore_cap"|"zscore_remove"|"normalize_minmax"|"normalize_zscore", iqr_multiplier?: number, zscore_threshold?: number }} params
   */
  const handleOutliers = useCallback(
    async (params) => {
      if (!sessionId) return;
      setIsLoading(true);
      setError(null);
      try {
        const result = await ApiService.handleOutliers(sessionId, params);
        _applyCleanResult(result);
        await refreshProfile();
        const steps = await ApiService.getCleaningSteps(sessionId);
        setCleaningSteps(steps.steps || []);
        invalidateProject(sessionId);
        return result;
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, _applyCleanResult, refreshProfile],
  );

  /**
   * Batch handle outliers across multiple columns.
   * @param {Array<OutlierParams>} operations
   */
  const batchOutliers = useCallback(
    async (operations) => {
      if (!sessionId) return;
      setIsLoading(true);
      setError(null);
      try {
        const result = await ApiService.batchOutliers(sessionId, operations);
        _applyCleanResult(result);
        await refreshProfile();
        const steps = await ApiService.getCleaningSteps(sessionId);
        setCleaningSteps(steps.steps || []);
        invalidateProject(sessionId);
        return result;
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, _applyCleanResult, refreshProfile],
  );

  /**
   * Fix type inconsistencies.
   * @param {{ columns?: string[], method: "mean"|"median"|"mode", numeric_only?: boolean }} params
   */
  const handleTypeInconsistencies = useCallback(
    async (params) => {
      if (!sessionId) return;
      setIsLoading(true);
      setError(null);
      try {
        const result = await ApiService.handleTypeInconsistencies(
          sessionId,
          params,
        );
        _applyCleanResult(result);
        await refreshProfile();
        const steps = await ApiService.getCleaningSteps(sessionId);
        setCleaningSteps(steps.steps || []);
        invalidateProject(sessionId);
        return result;
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId, _applyCleanResult, refreshProfile],
  );

  const getCleaningSteps = useCallback(async () => {
    if (!sessionId) return [];
    try {
      const r = await ApiService.getCleaningSteps(sessionId);
      setCleaningSteps(r.steps || []);
      return r.steps || [];
    } catch (err) {
      _setErr(err);
      return [];
    }
  }, [sessionId]);

  // ── ─── VISUALIZATION ─────────────────────────────────────────────────────

  /**
   * Fetch chart data from the backend.
   * @param {{
   *   chart_type: "line"|"bar"|"histogram"|"boxplot"|"pie"|"donut"|"scatter"|"heatmap"|"violin"|"area",
   *   x_column?: string, y_column?: string, color_column?: string,
   *   bins?: number, top_n?: number, aggregation?: string, use_cleaned?: boolean
   * }} params
   */
  const visualize = useCallback(
    async (params) => {
      if (!sessionId) return null;
      setIsLoading(true);
      setError(null);
      try {
        const result = await ApiService.visualize(sessionId, params);
        setLastChartData(result.chart);
        return result.chart;
      } catch (err) {
        _setErr(err);
        throw err;
      } finally {
        setIsLoading(false);
      }
    },
    [sessionId],
  );

  const loadVizColumns = useCallback(async () => {
    if (!sessionId) return [];
    try {
      const r = await ApiService.getVisualizableColumns(sessionId);
      setVizColumns(r.columns || []);
      return r.columns || [];
    } catch (err) {
      _setErr(err);
      return [];
    }
  }, [sessionId]);

  // ── Export ────────────────────────────────────────────────────────────────

  const downloadCsv = useCallback(() => {
    if (!sessionId) return;
    window.open(ApiService.exportCsv(sessionId), "_blank");
  }, [sessionId]);

  const downloadExcel = useCallback(() => {
    if (!sessionId) return;
    window.open(ApiService.exportExcel(sessionId), "_blank");
  }, [sessionId]);

  // ── Return API ────────────────────────────────────────────────────────────

  return {
    // ── State
    sessionId,
    filename,
    profile,
    selectedColumn,
    selectedColumnDetails,
    highlightMode,
    isLoading,
    error,
    pendingChanges,
    changeCount,
    cleaningSteps,
    vizColumns,
    lastChartData,
    cleaningResult,

    // ── Profile actions
    uploadFile,
    loadSession,
    selectColumn,
    setHighlightMode,
    updateCell,
    batchUpdateCells,
    updateColumnType,
    getColumnValues,
    saveChanges,
    resetChanges,
    getChangesLog,
    refreshProfile,

    // ── Cleaning actions
    imputeColumn,
    batchImpute,
    handleDuplicates,
    handleOutliers,
    batchOutliers,
    handleTypeInconsistencies,
    getCleaningSteps,

    // ── Visualization actions
    visualize,
    loadVizColumns,

    // ── Export
    downloadCsv,
    downloadExcel,
  };
};
