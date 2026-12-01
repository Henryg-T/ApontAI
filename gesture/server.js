
require('dotenv').config();

const express = require('express');
const app = express();
const http = require('http').createServer(app);
const io = require('socket.io')(http, {
  cors: {
    origin: '*',
    methods: ['GET', 'POST']
  }
});

const multer = require('multer');
const path = require('path');
const fs = require('fs');

const mysql = require('mysql2/promise');
const bcrypt = require('bcryptjs');
const cors = require('cors');

// ==========================================
// CONFIGURAÇÕES
// ==========================================

const PORT = process.env.PORT || 3000;
const UPLOADS_DIR = path.join(__dirname, 'public', 'uploads');

const db = mysql.createPool({
  host: process.env.DB_HOST,
  user: process.env.DB_USER,
  password: process.env.DB_PASSWORD,
  database: process.env.DB_NAME,
  waitForConnections: true,
  connectionLimit: 10,
  queueLimit: 0
});

app.use(cors());
app.use(express.json({ limit: '1mb' }));
app.use(express.static(path.join(__dirname, 'public')));

if (!fs.existsSync(UPLOADS_DIR)) {
  fs.mkdirSync(UPLOADS_DIR, { recursive: true });
}

// ==========================================
// CADASTRO DE USUÁRIOS
// ==========================================

app.post('/slidesGestus', async (req, res) => {
  try {
    const nome = String(req.body.nome || '').trim();
    const email = String(req.body.email || '').trim().toLowerCase();
    const senha = req.body.senha;

    if (!nome || !email || typeof senha !== 'string' || !senha) {
      return res.status(400).json({
        message: 'Preencha todos os campos.'
      });
    }

    if (senha.length < 6) {
      return res.status(400).json({
        message: 'A senha deve ter pelo menos 6 caracteres.'
      });
    }

    const [usuarios] = await db.execute(
      'SELECT id FROM slidesGestus_users WHERE email = ?',
      [email]
    );

    if (usuarios.length > 0) {
      return res.status(409).json({
        message: 'Este e-mail já está cadastrado.'
      });
    }

    const senhaHash = await bcrypt.hash(senha, 10);

    await db.execute(
      `INSERT INTO slidesGestus_users (nome, email, senha)
       VALUES (?, ?, ?)`,
      [nome, email, senhaHash]
    );

    return res.status(201).json({
      success: true,
      message: 'Usuário cadastrado com sucesso!'
    });

  } catch (erro) {
    console.error('[Cadastro] Erro:', erro);

    if (erro.code === 'ER_DUP_ENTRY') {
      return res.status(409).json({
        message: 'Este e-mail já está cadastrado.'
      });
    }

    return res.status(500).json({
      message: 'Erro interno ao cadastrar usuário.'
    });
  }
});

// ==========================================
// LOGIN DE USUÁRIOS
// ==========================================

app.post('/login', async (req, res) => {
  try {
    const email = String(req.body.email || '').trim().toLowerCase();
    const senha = req.body.senha;

    if (!email || typeof senha !== 'string' || !senha) {
      return res.status(400).json({
        message: 'Informe e-mail e senha.'
      });
    }

    const [usuarios] = await db.execute(
      `SELECT id, nome, email, senha
       FROM slidesGestus_users
       WHERE email = ?`,
      [email]
    );

    if (usuarios.length === 0) {
      return res.status(401).json({
        message: 'E-mail ou senha incorretos.'
      });
    }

    const usuario = usuarios[0];

    const senhaValida = await bcrypt.compare(
      senha,
      usuario.senha
    );

    if (!senhaValida) {
      return res.status(401).json({
        message: 'E-mail ou senha incorretos.'
      });
    }

    return res.json({
      success: true,
      message: 'Login realizado com sucesso!',
      usuario: {
        id: usuario.id,
        nome: usuario.nome,
        email: usuario.email
      }
    });

  } catch (erro) {
    console.error('[Login] Erro:', erro);

    return res.status(500).json({
      message: 'Erro interno ao realizar login.'
    });
  }
});

// ==========================================
// ESTADO DA APRESENTAÇÃO
// ==========================================

let session = {
  slides: [],
  current: 0,
  drawMode: false,
  laserMode: false
};

// ==========================================
// UPLOAD DE SLIDES
// ==========================================

const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    cb(null, UPLOADS_DIR);
  },

  filename: (req, file, cb) => {
    const ext = path.extname(file.originalname) || '.jpg';

    cb(
      null,
      `slide_${Date.now()}_${Math.floor(Math.random() * 9999)}${ext}`
    );
  }
});

const upload = multer({
  storage,
  limits: { fileSize: 50 * 1024 * 1024 }
});

app.post('/upload', upload.array('slides', 100), (req, res) => {
  console.log(
    '[Upload] Arquivos recebidos:',
    req.files ? req.files.length : 0
  );

  if (!req.files || req.files.length === 0) {
    return res.status(400).json({
      error: 'Nenhum arquivo enviado'
    });
  }

  const novos = req.files.map(f => `/uploads/${f.filename}`);

  session.slides.push(...novos);
  session.current = 0;

  io.emit('slides_updated', {
    slides: session.slides,
    current: session.current
  });

  res.json({
    success: true,
    slides: session.slides
  });
});

// ==========================================
// LIMPAR SLIDES
// ==========================================

app.delete('/slides', (req, res) => {
  session.slides.forEach(s => {
    const fp = path.join(__dirname, 'public', s);

    if (fs.existsSync(fp)) {
      fs.unlinkSync(fp);
    }
  });

  session.slides = [];
  session.current = 0;

  io.emit('slides_updated', {
    slides: [],
    current: 0
  });

  res.json({ success: true });
});

// ==========================================
// ESTADO ATUAL
// ==========================================

app.get('/state', (req, res) => {
  res.json(session);
});

// ==========================================
// WEBSOCKET
// ==========================================

io.on('connection', (socket) => {
  console.log(`[WS] Cliente conectado: ${socket.id}`);

  socket.emit('slides_updated', {
    slides: session.slides,
    current: session.current
  });

  socket.on('gesture', (data) => {
    console.log(`[Gesto] ${data.type}`);

    handleGesture(data.type);
    io.emit('gesture', data);
  });

  socket.on('cursor', (data) => {
    io.emit('cursor', data);
  });

  socket.on('draw_point', (data) => {
    io.emit('draw_point', data);
  });

  socket.on('disconnect', () => {
    console.log(`[WS] Desconectado: ${socket.id}`);
  });
});

// ==========================================
// CONTROLE DOS GESTOS
// ==========================================

function handleGesture(type) {
  switch (type) {
    case 'next':
      if (session.current < session.slides.length - 1) {
        session.current++;
        io.emit('slide_change', {
          current: session.current
        });
      }
      break;

    case 'prev':
      if (session.current > 0) {
        session.current--;
        io.emit('slide_change', {
          current: session.current
        });
      }
      break;

    case 'draw_on':
      session.drawMode = true;
      io.emit('mode_change', { drawMode: true });
      break;

    case 'draw_off':
      session.drawMode = false;
      io.emit('mode_change', { drawMode: false });
      break;

    case 'laser_on':
      session.laserMode = true;
      io.emit('mode_change', { laserMode: true });
      break;

    case 'laser_off':
      session.laserMode = false;
      io.emit('mode_change', { laserMode: false });
      break;

    case 'clear':
      io.emit('clear_canvas');
      break;
  }
}

// ==========================================
// INICIALIZAÇÃO DO SERVIDOR
// ==========================================

async function iniciarServidor() {
  try {
    await db.query('SELECT 1');

    console.log('[MySQL] Conectado ao apontaiDatabase!');

    http.listen(PORT, '0.0.0.0', () => {
      console.log(`GestureSlide rodando em http://localhost:${PORT}`);
    });

  } catch (erro) {
    console.error('[MySQL] Não foi possível conectar:', erro.message);
    process.exit(1);
  }
}

iniciarServidor();
