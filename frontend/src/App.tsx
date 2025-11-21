import { useState } from 'react'
import { Search, Building2, Loader2 } from 'lucide-react'
import './App.css'

interface AnalysisResult {
  company_name: string
  layer: number
  layer_name: string
  layer_name_ja: string
  definition: string
  reasoning: string
  criteria_met: Record<string, string>
  layer_criteria: Record<string, string | number | Record<string, number>>
  founded_year: number | null
  revenue: string | null
  data_sources: string[]
  out_of_scope: boolean
  out_of_scope_reason: string | null
}

function App() {
  const [companyName, setCompanyName] = useState('')
  const [loading, setLoading] = useState(false)
  const [result, setResult] = useState<AnalysisResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  const handleAnalyze = async () => {
    if (!companyName.trim()) return

    setLoading(true)
    setError(null)
    setResult(null)

    try {
      const apiUrl = import.meta.env.VITE_API_URL || 'http://localhost:8000'
      const response = await fetch(`${apiUrl}/api/analyze`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ company_name: companyName }),
      })

      if (!response.ok) {
        throw new Error('分析に失敗しました')
      }

      const data = await response.json()
      setResult(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : '分析中にエラーが発生しました')
    } finally {
      setLoading(false)
    }
  }

  const getLayerColor = (layer: number) => {
    const colors = [
      'bg-gray-100 text-gray-800',
      'bg-blue-100 text-blue-800',
      'bg-green-100 text-green-800',
      'bg-yellow-100 text-yellow-800',
      'bg-orange-100 text-orange-800',
      'bg-purple-100 text-purple-800',
    ]
    return colors[layer] || colors[0]
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100">
      <div className="max-w-4xl mx-auto px-4 py-8">
        <div className="text-center mb-8">
          <div className="flex items-center justify-center gap-3 mb-4">
            <Building2 className="w-10 h-10 text-slate-700" />
            <h1 className="text-4xl font-bold text-slate-800">スタートアップ分析</h1>
          </div>
          <p className="text-slate-600">パラダイムシフト6階層モデルによる企業分析</p>
        </div>

        <div className="bg-white rounded-lg shadow-lg p-6 mb-8">
          <h2 className="text-xl font-semibold text-slate-800 mb-2">スタートアップを分析</h2>
          <p className="text-slate-600 text-sm mb-4">
            企業名を入力して、パラダイムシフトのどの階層に位置するか分析します
          </p>
          
          <div className="flex gap-2">
            <input
              type="text"
              value={companyName}
              onChange={(e) => setCompanyName(e.target.value)}
              onKeyPress={(e) => e.key === 'Enter' && handleAnalyze()}
              placeholder="例: Airbnb, Uber, Stripe..."
              className="flex-1 px-4 py-2 border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-500"
              disabled={loading}
            />
            <button
              onClick={handleAnalyze}
              disabled={loading || !companyName.trim()}
              className="px-6 py-2 bg-slate-800 text-white rounded-lg hover:bg-slate-700 disabled:bg-slate-300 disabled:cursor-not-allowed flex items-center gap-2 transition-colors"
            >
              {loading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  分析中
                </>
              ) : (
                <>
                  <Search className="w-4 h-4" />
                  分析
                </>
              )}
            </button>
          </div>
        </div>

        {error && (
          <div className="bg-red-50 border border-red-200 rounded-lg p-4 mb-8">
            <p className="text-red-800">{error}</p>
          </div>
        )}

        {result && (
          <div className="bg-white rounded-lg shadow-lg p-6 mb-8">
            <h2 className="text-2xl font-bold text-slate-800 mb-4">{result.company_name}</h2>
            
            <div className="flex items-center gap-3 mb-6">
              <span className={`px-4 py-2 rounded-lg font-semibold ${getLayerColor(result.layer)}`}>
                Layer {result.layer}
              </span>
              <span className="text-xl font-semibold text-slate-800">
                {result.layer_name}
              </span>
              <span className="text-lg text-slate-600">
                ({result.layer_name_ja})
              </span>
              {result.out_of_scope && (
                <span className="px-3 py-1 bg-yellow-100 text-yellow-800 rounded text-sm">
                  ルールベース
                </span>
              )}
            </div>

            {result.out_of_scope && result.out_of_scope_reason && (
              <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-4 mb-6">
                <p className="text-yellow-800 font-semibold">対象外</p>
                <p className="text-yellow-700 mt-2">{result.out_of_scope_reason}</p>
              </div>
            )}

            <div className="mb-6">
              <h3 className="text-lg font-semibold text-slate-800 mb-2">定義</h3>
              <p className="text-slate-700">{result.definition}</p>
            </div>

            <div className="mb-6">
              <h3 className="text-lg font-semibold text-slate-800 mb-2">分析理由</h3>
              <p className="text-slate-700 whitespace-pre-line">{result.reasoning}</p>
            </div>

            {result.data_sources && result.data_sources.length > 0 && (
              <div className="mb-6">
                <h3 className="text-lg font-semibold text-slate-800 mb-3">データソース</h3>
                <div className="flex flex-wrap gap-2">
                  {result.data_sources.map((source, index) => (
                    <span
                      key={index}
                      className="px-3 py-1 bg-blue-100 text-blue-800 rounded-full text-sm font-medium"
                    >
                      {source}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {Object.keys(result.criteria_met).length > 0 && (
              <div className="mb-6">
                <h3 className="text-lg font-semibold text-slate-800 mb-3">満たされた基準</h3>
                <div className="space-y-3">
                  {Object.entries(result.criteria_met).map(([key, value]) => (
                    <div key={key} className="bg-slate-50 rounded-lg p-3">
                      <p className="font-semibold text-slate-700 mb-1">{key}</p>
                      <p className="text-slate-600">{value}</p>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <h3 className="text-lg font-semibold text-slate-800 mb-3">階層の基準</h3>
              <pre className="bg-slate-50 rounded-lg p-4 overflow-x-auto text-sm text-slate-700">
                {JSON.stringify(result.layer_criteria, null, 2)}
              </pre>
            </div>
          </div>
        )}

        <div className="text-center text-slate-600 text-sm">
          <p>パラダイムシフト6階層モデル (1990年以降創業のスタートアップ対象)</p>
          <p className="mt-2 text-xs text-slate-500">
            この分析はEDINET API、Wikipedia API、手動入力データベースから収集した情報に基づいています
          </p>
        </div>
      </div>
    </div>
  )
}

export default App
