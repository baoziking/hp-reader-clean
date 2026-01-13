import SwiftUI
import AVFoundation
import Combine

// MARK: - 音频播放器
class AudioPlayerManager: NSObject, ObservableObject {
    private var player: AVPlayer?
    private var playerItem: AVPlayerItem?
    @Published var isPlaying = false
    @Published var isLoading = false

    func play(filename: String?) {
        guard let filename = filename, !filename.isEmpty else {
            print("No audio filename")
            return
        }

        let urlString = "\(APIConfig.baseURL.replacingOccurrences(of: "/api", with: ""))/api/audio/\(filename)"
        guard let url = URL(string: urlString) else {
            print("Invalid audio URL: \(urlString)")
            return
        }

        print("Playing audio: \(urlString)")
        isLoading = true

        // 停止当前播放
        stop()

        // 创建新的播放器
        playerItem = AVPlayerItem(url: url)
        player = AVPlayer(playerItem: playerItem)

        // 监听播放完成
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(playerDidFinishPlaying),
            name: .AVPlayerItemDidPlayToEndTime,
            object: playerItem
        )

        player?.play()
        isPlaying = true
        isLoading = false
    }

    @objc private func playerDidFinishPlaying() {
        DispatchQueue.main.async {
            self.isPlaying = false
        }
    }

    func stop() {
        player?.pause()
        player = nil
        if let item = playerItem {
            NotificationCenter.default.removeObserver(self, name: .AVPlayerItemDidPlayToEndTime, object: item)
        }
        playerItem = nil
        isPlaying = false
    }

    func toggle(filename: String?) {
        if isPlaying {
            stop()
        } else {
            play(filename: filename)
        }
    }

    deinit {
        stop()
    }
}

// MARK: - 主视图
struct ContentView: View {
    @State private var books: [BookResponse] = []
    @State private var isLoading = true
    @State private var errorMessage: String?

    var body: some View {
        NavigationStack {
            Group {
                if isLoading {
                    ProgressView("加载中...")
                } else if let error = errorMessage {
                    VStack(spacing: 20) {
                        Image(systemName: "wifi.exclamationmark")
                            .font(.system(size: 50))
                            .foregroundColor(.secondary)
                        Text(error)
                            .foregroundColor(.secondary)
                        Button("重试") {
                            Task { await loadBooks() }
                        }
                        .buttonStyle(.borderedProminent)
                    }
                } else {
                    List(books) { book in
                        NavigationLink(destination: ChapterListView(book: book)) {
                            BookRow(book: book)
                        }
                    }
                }
            }
            .navigationTitle("HP Reader")
        }
        .task {
            await loadBooks()
        }
    }

    func loadBooks() async {
        isLoading = true
        errorMessage = nil
        do {
            books = try await APIService.shared.fetchBooks()
            isLoading = false
        } catch {
            errorMessage = "无法连接服务器"
            isLoading = false
        }
    }
}

// MARK: - 书籍行
struct BookRow: View {
    let book: BookResponse

    var body: some View {
        HStack(spacing: 15) {
            Text(book.coverEmoji ?? "📖")
                .font(.system(size: 40))

            VStack(alignment: .leading, spacing: 4) {
                Text(book.title)
                    .font(.headline)
                if let author = book.author {
                    Text(author)
                        .font(.subheadline)
                        .foregroundColor(.secondary)
                }
            }
        }
        .padding(.vertical, 8)
    }
}

// MARK: - 章节列表
struct ChapterListView: View {
    let book: BookResponse
    @State private var chapters: [ChapterInfo] = []
    @State private var isLoading = true

    var body: some View {
        Group {
            if isLoading {
                ProgressView("加载章节...")
            } else {
                List(chapters) { chapter in
                    NavigationLink(destination: ReadingView(bookId: book.id, chapter: chapter)) {
                        HStack {
                            Text("\(chapter.chapterNum)")
                                .font(.caption)
                                .fontWeight(.bold)
                                .foregroundColor(.white)
                                .frame(width: 28, height: 28)
                                .background(chapter.audioReady ? Color.green : Color.blue)
                                .cornerRadius(6)

                            VStack(alignment: .leading, spacing: 2) {
                                Text(chapter.title ?? "Chapter \(chapter.chapterNum)")
                                    .font(.body)
                                Text("\(chapter.sentenceCount) 句")
                                    .font(.caption)
                                    .foregroundColor(.secondary)
                            }

                            Spacer()

                            if chapter.audioReady {
                                Image(systemName: "speaker.wave.2.fill")
                                    .foregroundColor(.green)
                                    .font(.caption)
                            }
                        }
                    }
                }
            }
        }
        .navigationTitle(book.title)
        .task {
            do {
                chapters = try await APIService.shared.fetchChapters(bookId: book.id)
            } catch {
                print("Failed to load chapters: \(error)")
            }
            isLoading = false
        }
    }
}

// MARK: - 阅读界面
struct ReadingView: View {
    let bookId: Int
    let chapter: ChapterInfo

    @State private var chapterData: ChapterLearningResponse?
    @State private var isLoading = true
    @State private var currentIndex = 0
    @State private var showGrammar = true
    @State private var showVocabulary = true
    @StateObject private var audioPlayer = AudioPlayerManager()

    var body: some View {
        Group {
            if isLoading {
                ProgressView("加载句子...")
            } else if let data = chapterData, !data.sentences.isEmpty {
                VStack(spacing: 0) {
                    // 进度条
                    ProgressView(value: Double(currentIndex + 1), total: Double(data.sentences.count))
                        .padding(.horizontal)

                    Text("\(currentIndex + 1) / \(data.sentences.count)")
                        .font(.caption)
                        .foregroundColor(.secondary)
                        .padding(.top, 4)

                    // 当前句子
                    let sentence = data.sentences[currentIndex]

                    ScrollView {
                        VStack(spacing: 20) {
                            Text(sentence.originalText)
                                .font(.title2)
                                .multilineTextAlignment(.center)
                                .padding(.horizontal)
                                .padding(.top, 20)

                            if let translation = sentence.translation {
                                Text(translation)
                                    .font(.body)
                                    .foregroundColor(.secondary)
                                    .multilineTextAlignment(.center)
                                    .padding(.horizontal)
                            }

                            // 语法分析
                            if !sentence.grammarAnalysis.isEmpty && showGrammar {
                                VStack(alignment: .leading, spacing: 12) {
                                    HStack {
                                        Text("语法分析")
                                            .font(.headline)
                                        Spacer()
                                        Button(action: { showGrammar.toggle() }) {
                                            Image(systemName: "chevron.up")
                                                .foregroundColor(.secondary)
                                        }
                                    }
                                    .padding(.top, 10)

                                    ForEach(Array(sentence.grammarAnalysis.enumerated()), id: \.offset) { index, item in
                                        GrammarItemView(item: item)
                                    }
                                }
                                .padding(.horizontal)
                            } else if !sentence.grammarAnalysis.isEmpty {
                                Button(action: { showGrammar.toggle() }) {
                                    HStack {
                                        Text("显示语法分析")
                                            .font(.subheadline)
                                        Image(systemName: "chevron.down")
                                    }
                                    .foregroundColor(.blue)
                                }
                                .padding(.top, 10)
                            }

                            // 词汇
                            if !sentence.vocabulary.isEmpty && showVocabulary {
                                VStack(alignment: .leading, spacing: 12) {
                                    HStack {
                                        Text("词汇")
                                            .font(.headline)
                                        Spacer()
                                        Button(action: { showVocabulary.toggle() }) {
                                            Image(systemName: "chevron.up")
                                                .foregroundColor(.secondary)
                                        }
                                    }
                                    .padding(.top, 10)

                                    ForEach(Array(sentence.vocabulary.enumerated()), id: \.offset) { index, item in
                                        VocabularyItemView(item: item)
                                    }
                                }
                                .padding(.horizontal)
                            } else if !sentence.vocabulary.isEmpty {
                                Button(action: { showVocabulary.toggle() }) {
                                    HStack {
                                        Text("显示词汇")
                                            .font(.subheadline)
                                        Image(systemName: "chevron.down")
                                    }
                                    .foregroundColor(.blue)
                                }
                                .padding(.top, 10)
                            }
                        }
                        .padding(.bottom, 20)
                    }

                    // 控制按钮
                    HStack(spacing: 40) {
                        Button(action: previousSentence) {
                            Image(systemName: "chevron.left.circle.fill")
                                .font(.system(size: 50))
                        }
                        .disabled(currentIndex == 0)

                        Button(action: {
                            audioPlayer.toggle(filename: sentence.audioFilename)
                        }) {
                            if audioPlayer.isLoading {
                                ProgressView()
                                    .frame(width: 70, height: 70)
                            } else {
                                Image(systemName: audioPlayer.isPlaying ? "stop.circle.fill" : "play.circle.fill")
                                    .font(.system(size: 70))
                                    .foregroundColor(sentence.audioFilename != nil ? .blue : .gray)
                            }
                        }
                        .disabled(sentence.audioFilename == nil)

                        Button(action: nextSentence) {
                            Image(systemName: "chevron.right.circle.fill")
                                .font(.system(size: 50))
                        }
                        .disabled(currentIndex >= data.sentences.count - 1)
                    }
                    .padding(.bottom, 40)
                }
            } else {
                Text("暂无句子数据")
                    .foregroundColor(.secondary)
            }
        }
        .navigationTitle(chapter.title ?? "Ch \(chapter.chapterNum)")
        .navigationBarTitleDisplayMode(.inline)
        .task {
            await loadChapter()
        }
        .onDisappear {
            audioPlayer.stop()
        }
    }

    func loadChapter() async {
        do {
            chapterData = try await APIService.shared.fetchChapterForLearning(
                bookId: bookId,
                chapterNum: chapter.chapterNum
            )
        } catch {
            print("Failed to load chapter: \(error)")
        }
        isLoading = false
    }

    func previousSentence() {
        if currentIndex > 0 {
            audioPlayer.stop()
            currentIndex -= 1
        }
    }

    func nextSentence() {
        if let data = chapterData, currentIndex < data.sentences.count - 1 {
            audioPlayer.stop()
            currentIndex += 1
        }
    }
}

// MARK: - 语法分析项视图
struct GrammarItemView: View {
    let item: GrammarItem

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(item.type)
                    .font(.caption)
                    .fontWeight(.bold)
                    .foregroundColor(.white)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(Color.blue)
                    .cornerRadius(4)

                Text(item.target)
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundColor(.primary)
            }

            ForEach(item.details, id: \.self) { detail in
                Text("• \(detail)")
                    .font(.caption)
                    .foregroundColor(.secondary)
            }
        }
        .padding()
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.systemGray6))
        .cornerRadius(8)
    }
}

// MARK: - 词汇项视图
struct VocabularyItemView: View {
    let item: VocabularyItem

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(item.word)
                    .font(.subheadline)
                    .fontWeight(.bold)

                if let pronunciation = item.pronunciation, !pronunciation.isEmpty {
                    Text("/\(pronunciation)/")
                        .font(.caption)
                        .foregroundColor(.secondary)
                }

                if let pos = item.partOfSpeech, !pos.isEmpty {
                    Text(pos)
                        .font(.caption)
                        .foregroundColor(.orange)
                }

                if let level = item.level, !level.isEmpty {
                    Text(level)
                        .font(.caption2)
                        .fontWeight(.bold)
                        .foregroundColor(.white)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(levelColor(level))
                        .cornerRadius(4)
                }
            }

            if let definition = item.definition, !definition.isEmpty {
                Text(definition)
                    .font(.caption)
                    .foregroundColor(.secondary)
            }
        }
        .padding()
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color(.systemGray6))
        .cornerRadius(8)
    }

    func levelColor(_ level: String) -> Color {
        switch level.uppercased() {
        case "A1", "A2": return .green
        case "B1", "B2": return .blue
        case "C1", "C2": return .purple
        default: return .gray
        }
    }
}

#Preview {
    ContentView()
}
