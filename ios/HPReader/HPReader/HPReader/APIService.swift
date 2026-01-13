import Foundation

// MARK: - API 配置
enum APIConfig {
    static let baseURL = "http://192.168.99.38:8000/api"
    static let defaultUserId = 1  // 默认用户ID
}

// MARK: - API 响应模型
struct BookResponse: Codable, Identifiable {
    let id: Int
    let title: String
    let author: String?
    let coverEmoji: String?

    enum CodingKeys: String, CodingKey {
        case id, title, author
        case coverEmoji = "cover_emoji"
    }
}

struct ChapterStatusResponse: Codable {
    let bookId: Int
    let chapters: [ChapterInfo]

    enum CodingKeys: String, CodingKey {
        case bookId = "book_id"
        case chapters
    }
}

struct ChapterInfo: Codable, Identifiable {
    let chapterNum: Int
    let title: String?
    let titleCn: String?
    let sentenceCount: Int
    let importStatus: String?
    let audioReady: Bool

    var id: Int { chapterNum }

    enum CodingKeys: String, CodingKey {
        case chapterNum = "chapter_num"
        case title
        case titleCn = "title_cn"
        case sentenceCount = "sentence_count"
        case importStatus = "import_status"
        case audioReady = "audio_ready"
    }
}

// MARK: - 学习章节响应
struct ChapterLearningResponse: Codable {
    let id: Int
    let bookId: Int
    let number: Int
    let title: String?
    let bookTitle: String
    let sentences: [SentenceResponse]
    let totalSentences: Int
    let listenedCount: Int
    let masteredCount: Int

    enum CodingKeys: String, CodingKey {
        case id
        case bookId = "book_id"
        case number, title
        case bookTitle = "book_title"
        case sentences
        case totalSentences = "total_sentences"
        case listenedCount = "listened_count"
        case masteredCount = "mastered_count"
    }
}

// MARK: - 语法分析项
struct GrammarItem: Codable {
    let type: String
    let target: String
    let details: [String]
}

// MARK: - 词汇项
struct VocabularyItem: Codable {
    let word: String
    let pronunciation: String?
    let partOfSpeech: String?
    let level: String?
    let definition: String?

    enum CodingKeys: String, CodingKey {
        case word, pronunciation, level, definition
        case partOfSpeech = "part_of_speech"
    }
}

struct SentenceResponse: Identifiable {
    let id: Int
    let chapterId: Int
    let paragraphNum: Int
    let sentenceNum: Int
    let orderIndex: Int
    let originalText: String
    let translation: String?
    let audioFilename: String?
    let audioGenerated: Bool
    let listened: Bool
    let listenCount: Int
    let mastered: Bool
    let grammarAnalysis: [GrammarItem]
    let vocabulary: [VocabularyItem]
}

extension SentenceResponse: Codable {
    enum CodingKeys: String, CodingKey {
        case id
        case chapterId = "chapter_id"
        case paragraphNum = "paragraph_num"
        case sentenceNum = "sentence_num"
        case orderIndex = "order_index"
        case originalText = "original_text"
        case translation
        case audioFilename = "audio_filename"
        case audioGenerated = "audio_generated"
        case listened
        case listenCount = "listen_count"
        case mastered
        case grammarAnalysis = "grammar_analysis"
        case vocabulary
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(Int.self, forKey: .id)
        chapterId = try container.decode(Int.self, forKey: .chapterId)
        paragraphNum = try container.decode(Int.self, forKey: .paragraphNum)
        sentenceNum = try container.decode(Int.self, forKey: .sentenceNum)
        orderIndex = try container.decode(Int.self, forKey: .orderIndex)
        originalText = try container.decode(String.self, forKey: .originalText)
        translation = try container.decodeIfPresent(String.self, forKey: .translation)
        audioFilename = try container.decodeIfPresent(String.self, forKey: .audioFilename)
        audioGenerated = try container.decodeIfPresent(Bool.self, forKey: .audioGenerated) ?? false
        listened = try container.decodeIfPresent(Bool.self, forKey: .listened) ?? false
        listenCount = try container.decodeIfPresent(Int.self, forKey: .listenCount) ?? 0
        mastered = try container.decodeIfPresent(Bool.self, forKey: .mastered) ?? false
        grammarAnalysis = try container.decodeIfPresent([GrammarItem].self, forKey: .grammarAnalysis) ?? []
        vocabulary = try container.decodeIfPresent([VocabularyItem].self, forKey: .vocabulary) ?? []
    }
}

// MARK: - API Service
class APIService {
    static let shared = APIService()

    private init() {}

    func fetchBooks() async throws -> [BookResponse] {
        let url = URL(string: "\(APIConfig.baseURL)/books/")!
        let (data, _) = try await URLSession.shared.data(from: url)
        return try JSONDecoder().decode([BookResponse].self, from: data)
    }

    func fetchChapters(bookId: Int) async throws -> [ChapterInfo] {
        let url = URL(string: "\(APIConfig.baseURL)/admin/status?book_id=\(bookId)")!
        let (data, _) = try await URLSession.shared.data(from: url)
        let response = try JSONDecoder().decode(ChapterStatusResponse.self, from: data)
        return response.chapters
    }

    func fetchChapterForLearning(bookId: Int, chapterNum: Int, userId: Int = 1) async throws -> ChapterLearningResponse {
        let url = URL(string: "\(APIConfig.baseURL)/books/\(bookId)/chapters/\(chapterNum)?user_id=\(userId)")!
        let (data, _) = try await URLSession.shared.data(from: url)
        return try JSONDecoder().decode(ChapterLearningResponse.self, from: data)
    }
}
