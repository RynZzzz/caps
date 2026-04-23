import React, { useCallback, useEffect, useMemo, useState } from "react";

/**
 * @param {{ column: {id: string, name: string, type: string} | null, stats: { total: number, unique: number, nullCount: number, typeErrors: number, outliers: number, min?: number|null, max?: number|null, avg?: number|null, median?: number|null, histogram?: Array<{min: number, max: number, count: number}>, topValues?: Array<[string, number]>, completenessPct: number }, visible: boolean, onClose: () => void, sessionId?: string|null, apiService: any, onValueUpdated?: () => Promise<void>|void, currentRows?: Array<Record<string, any>> }} props
 */
const ColumnOverviewPanel = ({
  column,
  stats,
  visible,
  onClose,
  sessionId,
  apiService,
  onValueUpdated,
  currentRows = [],
}) => {
  if (!visible || !column || !stats) return null;
  const [expandedSection, setExpandedSection] = useState(null);
  const [sectionData, setSectionData] = useState([]);
  const [sectionPage, setSectionPage] = useState(0);
  const [sectionTotal, setSectionTotal] = useState(0);
  const [sectionLoading, setSectionLoading] = useState(false);
  const [editingRowIdx, setEditingRowIdx] = useState(null);
  const [editingValue, setEditingValue] = useState("");
  const sectionLimit = 10;

  const sectionConfig = useMemo(
    () => ({
      missing: { label: "Missing Values", issueType: "missing", count: stats.nullCount },
      outliers: { label: "Outliers", issueType: "outlier", count: stats.outliers },
      type_errors: {
        label: "Type Errors",
        issueType: "type_inconsistency",
        count: stats.typeErrors,
      },
      unique: { label: "Unique Values", issueType: null, count: stats.unique },
    }),
    [stats],
  );

  const uniqueRows = useMemo(() => {
    const values = (currentRows || []).map((row, idx) => {
      const raw = row?.[column.id];
      const value = raw && typeof raw === "object" ? raw.value : raw;
      const display = raw && typeof raw === "object" ? raw.display_value : value;
      return {
        row_idx: row?._index ?? idx,
        value,
        display_value:
          display === null || display === undefined || display === ""
            ? "Empty"
            : String(display),
      };
    });
    const seen = new Set();
    return values.filter((item) => {
      const key = String(item.value ?? "__empty__");
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }, [currentRows, column.id]);

  const loadSection = useCallback(async () => {
    if (!expandedSection || !sessionId) return;
    setSectionLoading(true);
    try {
      if (expandedSection === "unique") {
        const start = sectionPage * sectionLimit;
        const pageItems = uniqueRows.slice(start, start + sectionLimit);
        setSectionData(pageItems);
        setSectionTotal(uniqueRows.length);
        return;
      }
      const config = sectionConfig[expandedSection];
      const result = await apiService.getColumnValues(sessionId, column.id, {
        issue_type: config.issueType,
        limit: sectionLimit,
        offset: sectionPage * sectionLimit,
      });
      setSectionData(result?.values || []);
      setSectionTotal(Number(result?.total || 0));
    } catch {
      setSectionData([]);
      setSectionTotal(0);
    } finally {
      setSectionLoading(false);
    }
  }, [
    expandedSection,
    sessionId,
    sectionPage,
    sectionLimit,
    apiService,
    column.id,
    sectionConfig,
    uniqueRows,
  ]);

  useEffect(() => {
    setSectionPage(0);
    setSectionData([]);
    setSectionTotal(0);
    setEditingRowIdx(null);
  }, [expandedSection, column.id]);

  useEffect(() => {
    loadSection();
  }, [loadSection]);

  const handleSaveInlineEdit = useCallback(
    async (rowIdx) => {
      if (!sessionId) return;
      await apiService.updateCell(sessionId, Number(rowIdx), column.id, editingValue);
      setEditingRowIdx(null);
      if (onValueUpdated) {
        await onValueUpdated();
      }
      await loadSection();
    },
    [sessionId, apiService, column.id, editingValue, onValueUpdated, loadSection],
  );

  const maxBinCount =
    stats.histogram && stats.histogram.length
      ? Math.max(...stats.histogram.map((bin) => bin.count), 1)
      : 1;

  return (
    <div className="w-full h-full">
      <div className="border-t border-gray-200 bg-white shadow-md px-4 py-4 relative h-full">
        <button
          onClick={onClose}
          className="absolute top-3 right-3 text-xs text-[#9CA3AF] hover:text-[#6B7280]"
        >
          ✕
        </button>
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-full bg-[#EEF2FF] flex items-center justify-center text-lg">
              📊
            </div>
            <div>
              <p className="text-sm font-semibold text-[#111827]">
                {column.name}
              </p>
              <p className="text-xs text-[#6A7282]">
                {column.type} • {stats.total} values
              </p>
            </div>
          </div>
          <span className="text-xs font-semibold text-[#16A34A] bg-[#DCFCE7] px-2 py-1 rounded-full">
            {stats.completenessPct.toFixed(1)}%
          </span>
        </div>

        <div className="grid grid-cols-4 gap-3 mt-4 text-xs text-[#4B5563]">
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Unique: {stats.unique}
          </div>
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Missing: {stats.nullCount}
          </div>
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Type Errors: {stats.typeErrors}
          </div>
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Outliers: {stats.outliers}
          </div>
        </div>

        <div className="grid grid-cols-4 gap-3 mt-3 text-xs text-[#4B5563]">
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Min: {stats.min ?? "-"}
          </div>
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Max: {stats.max ?? "-"}
          </div>
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Mean: {stats.avg !== null ? stats.avg.toFixed(2) : "-"}
          </div>
          <div className="rounded-lg bg-[#F9FAFB] p-2">
            Median: {stats.median !== null ? stats.median.toFixed(2) : "-"}
          </div>
        </div>

        {column.type === "number" && stats.histogram && (
          <div className="mt-4">
            <p className="text-xs font-medium text-[#374151] mb-2">
              Distribution
            </p>
            <div className="h-40 flex items-end gap-1 border-b border-l border-gray-300 pb-0 pl-8">
              {stats.histogram.map((bin, idx) => (
                <div
                  key={idx}
                  className="flex-1 flex flex-col items-center justify-end"
                >
                  <div
                    className="w-full bg-blue-500 rounded-t hover:bg-blue-600 transition"
                    style={{
                      height: `${(bin.count / maxBinCount) * 100}%`,
                      minHeight: bin.count > 0 ? "2px" : "0",
                    }}
                    title={`${bin.min.toFixed(1)}-${bin.max.toFixed(
                      1,
                    )}: ${bin.count} values`}
                  />
                </div>
              ))}
            </div>
            <div className="flex justify-between text-[10px] text-gray-500 mt-1 px-8">
              <span>{stats.min !== null ? stats.min.toFixed(1) : "-"}</span>
              <span>{stats.max !== null ? stats.max.toFixed(1) : "-"}</span>
            </div>
          </div>
        )}

        {column.type !== "number" && stats.topValues && (
          <div className="mt-4">
            <p className="text-xs font-medium text-[#374151] mb-2">
              Most Common
            </p>
            <div className="space-y-1 text-xs text-[#4B5563]">
              {stats.topValues.map(([value, count]) => (
                <div key={value} className="flex items-center gap-2">
                  <div className="flex-1 truncate">{value}</div>
                  <div className="w-24 h-3 bg-gray-200 rounded">
                    <div
                      className="h-3 bg-green-500 rounded"
                      style={{
                        width: `${
                          stats.total ? (count / stats.total) * 100 : 0
                        }%`,
                      }}
                    />
                  </div>
                  <div className="text-[10px] text-[#6B7280] w-8 text-right">
                    {count}
                  </div>
                </div>
              ))}
              {stats.topValues.length === 0 && (
                <div className="text-[10px] text-[#9CA3AF]">No values</div>
              )}
            </div>
          </div>
        )}
        <div className="mt-4 space-y-2">
          {Object.entries(sectionConfig).map(([key, config]) => (
            <div key={key} className="border border-gray-200 rounded-lg">
              <button
                onClick={() =>
                  setExpandedSection((prev) => (prev === key ? null : key))
                }
                className="w-full flex items-center justify-between px-3 py-2 text-sm text-[#374151] hover:bg-gray-50"
              >
                <span>{config.label}</span>
                <span className="text-xs bg-[#EEF2FF] text-[#4338CA] px-2 py-0.5 rounded-full">
                  {config.count}
                </span>
              </button>
              {expandedSection === key && (
                <div className="border-t border-gray-200 px-3 py-2">
                  {sectionLoading ? (
                    <div className="text-xs text-[#6B7280]">Loading...</div>
                  ) : (
                    <>
                      <div className="space-y-2 max-h-48 overflow-y-auto">
                        {sectionData.map((item) => (
                          <div
                            key={`${key}-${item.row_idx}-${item.display_value}`}
                            className="flex items-center gap-2 text-xs"
                          >
                            <span className="w-16 text-[#6B7280]">
                              Row {item.row_idx}
                            </span>
                            {editingRowIdx === item.row_idx ? (
                              <input
                                value={editingValue}
                                onChange={(e) => setEditingValue(e.target.value)}
                                className="flex-1 border border-gray-200 rounded px-2 py-1"
                              />
                            ) : (
                              <span className="flex-1 truncate text-[#374151]">
                                {item.display_value ?? "Empty"}
                              </span>
                            )}
                            {editingRowIdx === item.row_idx ? (
                              <button
                                onClick={() => handleSaveInlineEdit(item.row_idx)}
                                className="px-2 py-1 rounded bg-[#2B7FFF] text-white"
                              >
                                Save
                              </button>
                            ) : (
                              <button
                                onClick={() => {
                                  setEditingRowIdx(item.row_idx);
                                  setEditingValue(item.value ?? "");
                                }}
                                className="px-2 py-1 rounded border border-gray-200"
                              >
                                Edit
                              </button>
                            )}
                          </div>
                        ))}
                        {sectionData.length === 0 && (
                          <div className="text-xs text-[#9CA3AF]">No values</div>
                        )}
                      </div>
                      <div className="flex items-center justify-between mt-3">
                        <button
                          onClick={() => setSectionPage((prev) => Math.max(0, prev - 1))}
                          disabled={sectionPage === 0}
                          className="px-2 py-1 text-xs rounded border border-gray-200 disabled:opacity-40"
                        >
                          Previous
                        </button>
                        <span className="text-[11px] text-[#6B7280]">
                          Page {sectionPage + 1} /{" "}
                          {Math.max(1, Math.ceil(sectionTotal / sectionLimit))}
                        </span>
                        <button
                          onClick={() =>
                            setSectionPage((prev) =>
                              prev + 1 <
                              Math.max(1, Math.ceil(sectionTotal / sectionLimit))
                                ? prev + 1
                                : prev,
                            )
                          }
                          disabled={(sectionPage + 1) * sectionLimit >= sectionTotal}
                          className="px-2 py-1 text-xs rounded border border-gray-200 disabled:opacity-40"
                        >
                          Next
                        </button>
                      </div>
                    </>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

export default ColumnOverviewPanel;
